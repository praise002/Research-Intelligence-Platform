"""
Page discovery for a competitor's website, a fallback chain:

  1. robots.txt and sitemaps, walked by ultimate-sitemap-parser (usp)
  2. llms.txt, a curated list of important pages
  3. The home page and a few common paths, kept only if they answer

Each step runs only if the previous one found nothing. The most useful pages of
a step are kept, as ranked in pipes.py. A page robots.txt forbids is never kept,
by any step. A site that does not answer raises SourceDiscoveryFailed, and one
that forbids everything raises SiteForbidsDiscovery.
"""

import asyncio
import re
import time
import uuid
from http import HTTPStatus
from itertools import islice, takewhile
from urllib.parse import urljoin, urlsplit

import httpx
from usp.tree import sitemap_tree_for_homepage
from usp.web_client.abstract_client import (
    AbstractWebClient,
    AbstractWebClientSuccessResponse,
    WebClientErrorResponse,
)

from src.competitors.exceptions import SiteForbidsDiscovery, SourceDiscoveryFailed
from src.competitors.pipes import is_other_language, own_pages, rank_pages
from src.config import settings
from src.custom_logging import get_logger
from src.providers.robots import RobotsRules
from src.providers.safe_http import (
    Resolver,
    SafeAsyncTransport,
    SafeTransport,
    UnsafeUrlError,
    check_url,
    resolve_host,
)

log = get_logger(__name__)

# Tried, after the home page, only when no listing gave a page.
FALLBACK_PATHS = ["/pricing", "/features", "/blog", "/about"]
# Asked for to learn whether a site answers every address (R-SIT-1). A new
# suffix each time, so no site can have learned to answer it.
MADE_UP_PATH = "/arcip-no-such-page-"
MAX_PAGES = 10
# Ranked candidates, with spares for any that turn out not to be public.
MAX_CANDIDATES = 3 * MAX_PAGES
# Bounds on reading a huge site: pages, and the share of the time limit.
MAX_SCANNED_PAGES = 100_000
SCAN_TIME_SHARE = 0.8
REQUEST_TIMEOUT_SECONDS = 5
MAX_REDIRECTS = 5
# The sitemap walk stops early so what it found can still be checked and kept.
SITEMAP_TIME_SHARE = 0.6
# Listings get this share of the limit; checking the home page gets the rest.
LISTING_TIME_SHARE = 0.9


# The part of llms.txt that is read; robots.txt has the same limit (RFC 9309).
MAX_LLMS_BYTES = 500_000
# [name](address), the address bare or in <>, with an optional title.
MARKDOWN_LINK = re.compile(
    r"""\[[^\]\n]*\]\(\s*(<[^>\n]*>|[^)\s]*)(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)"""
)


def llms_addresses(text: str, base_url: str) -> list[str]:
    """Web addresses in the text of an llms.txt, in order; others are left out."""
    addresses = []
    for line in (line.strip() for line in text.splitlines()):
        if line.startswith("http"):
            addresses.append(line)
        for target in MARKDOWN_LINK.findall(line):
            target = target.strip("<>").strip()
            if not target or target.startswith("#"):
                continue
            address = urljoin(f"{base_url}/", target)
            if urlsplit(address).scheme in ("http", "https"):
                addresses.append(address)
    return addresses


class FoundPages(list[tuple[str, str]]):
    """
    The (url, source_type) pairs found. `guessed` is set when no listing gave
    a page and only the home page and common paths were checked (R-DIS-6).
    """

    guessed: bool = False


class _SitemapResponse(AbstractWebClientSuccessResponse):
    def __init__(self, response: httpx.Response, content: bytes) -> None:
        self._response = response
        self._content = content

    def status_code(self) -> int:
        return self._response.status_code

    def status_message(self) -> str:
        return self._response.reason_phrase

    def header(self, case_insensitive_name: str) -> str | None:
        return self._response.headers.get(case_insensitive_name)

    def raw_data(self) -> bytes:
        return self._content

    def url(self) -> str:
        return str(self._response.url)


class _SitemapWebClient(AbstractWebClient):
    """
    Replaces usp's own client, which would fetch any address a sitemap names.
    Every request goes through the injected client, and none starts after the
    deadline: usp runs in a thread that cannot be cancelled. Sitemaps of other
    languages are not fetched, as large sites list them by the dozen.
    """

    def __init__(self, client: httpx.Client, deadline: float) -> None:
        self._client = client
        self._deadline = deadline
        self._max_length: int | None = None

    def set_max_response_data_length(
        self, max_response_data_length: int | None
    ) -> None:
        self._max_length = max_response_data_length

    def get(self, url: str):
        if is_other_language(url):
            return WebClientErrorResponse(
                message="sitemap of another language", retryable=False
            )
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            return WebClientErrorResponse(
                message="discovery deadline passed", retryable=False
            )
        try:
            timeout = min(REQUEST_TIMEOUT_SECONDS, remaining)
            with self._client.stream("GET", url, timeout=timeout) as response:
                if response.status_code != HTTPStatus.OK:
                    message = f"{response.status_code} {response.reason_phrase}"
                    return WebClientErrorResponse(message=message, retryable=False)
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if self._max_length and len(content) >= self._max_length:
                        del content[self._max_length :]
                        break
                    if time.monotonic() >= self._deadline:
                        return WebClientErrorResponse(
                            message="discovery deadline passed", retryable=False
                        )
                return _SitemapResponse(response, bytes(content))
        except (httpx.HTTPError, httpx.InvalidURL, UnsafeUrlError) as exc:
            return WebClientErrorResponse(message=str(exc), retryable=False)


class SiteDiscovery:
    def __init__(
        self,
        resolver: Resolver = resolve_host,
        transport: httpx.BaseTransport | None = None,
        async_transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.resolver = resolver
        self.transport = transport
        self.async_transport = async_transport
        self.timeout_seconds = timeout_seconds or settings.DISCOVERY_TIMEOUT_SECONDS

    async def ensure_safe(self, url: str) -> None:
        """Raise UnsafeUrlError if the server must not fetch this URL."""
        await asyncio.to_thread(check_url, url, self.resolver)

    def _async_client(self) -> httpx.AsyncClient:
        transport = SafeAsyncTransport(
            self.resolver,
            self.async_transport
            or httpx.AsyncHTTPTransport(
                limits=httpx.Limits(max_keepalive_connections=0)
            ),
        )
        return httpx.AsyncClient(
            transport=transport,
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=True,
            max_redirects=MAX_REDIRECTS,
            trust_env=False,
            headers={"User-Agent": settings.CRAWLER_USER_AGENT},
        )

    async def discover(self, base_url: str) -> list[tuple[str, str]]:
        """
        Return (url, source_type) pairs for the first step that finds public
        pages that robots.txt allows, joined by the home page and common paths
        that answer. The whole search shares one time limit. When no step finds
        a page, only those that answer are returned, flagged as guessed.
        """
        started = time.monotonic()
        deadline = started + self.timeout_seconds * SITEMAP_TIME_SHARE
        scan_deadline = started + self.timeout_seconds * SCAN_TIME_SHARE
        async with self._async_client() as client:
            robots = RobotsRules(client)
            try:
                try:
                    async with asyncio.timeout(
                        self.timeout_seconds * LISTING_TIME_SHARE
                    ):
                        urls = await self._public_only(
                            await self._from_sitemaps(
                                base_url, deadline, scan_deadline
                            ),
                            robots,
                        )
                        if not urls:
                            listed = await self._from_llms_txt(client, base_url)
                            urls = await self._public_only(
                                rank_pages(
                                    own_pages(listed, base_url),
                                    base_url,
                                    MAX_CANDIDATES,
                                ),
                                robots,
                            )
                except TimeoutError:
                    log.warning("competitor.discovery.timed_out", url=base_url)
                    urls = []

                if urls:
                    return await self._with_well_known(
                        urls, base_url, client, robots, started
                    )
                log.warning("competitor.discovery.fallback_used", url=base_url)
                try:
                    async with asyncio.timeout(self._time_left(started)):
                        return await self._answering_pages(base_url, client, robots)
                except TimeoutError as exc:
                    log.warning("competitor.discovery.timed_out", url=base_url)
                    raise SourceDiscoveryFailed() from exc
            finally:
                await robots.aclose()

    def _time_left(self, started: float) -> float:
        """What the listings left of the limit, and at least what they were not given."""
        remaining = self.timeout_seconds - (time.monotonic() - started)
        return max(remaining, self.timeout_seconds * (1 - LISTING_TIME_SHARE))

    async def _with_well_known(
        self,
        urls: list[str],
        base_url: str,
        client: httpx.AsyncClient,
        robots: RobotsRules,
        started: float,
    ) -> FoundPages:
        """
        The listed pages with the home page and common paths that answer,
        ranked together (R-DIS-14): a large site's sitemap may have been read
        only in part. A site that does not answer now keeps its listed pages.
        """
        try:
            async with asyncio.timeout(self._time_left(started)):
                extra = await self._answering_pages(base_url, client, robots)
        except (TimeoutError, SourceDiscoveryFailed, SiteForbidsDiscovery):
            extra = []
        ranked = rank_pages([*urls, *(url for url, _ in extra)], base_url, MAX_PAGES)
        return FoundPages((url, "website") for url in ranked)

    async def _answering_pages(
        self, base_url: str, client: httpx.AsyncClient, robots: RobotsRules
    ) -> list[tuple[str, str]]:
        """
        The home page and common paths that robots.txt allows and that exist.
        A site that answers a made-up address with success answers everything,
        so only its home page is believed (R-SIT-1). A site that cannot be
        reached raises SourceDiscoveryFailed; one that allows none of them
        raises SiteForbidsDiscovery.
        """
        if await robots.is_down(base_url):
            raise SourceDiscoveryFailed()
        candidates = [base_url, *(f"{base_url}{path}" for path in FALLBACK_PATHS)]
        allowed = [url for url in candidates if await robots.allows(url)]
        if not allowed:
            raise SiteForbidsDiscovery()

        made_up = f"{base_url}{MADE_UP_PATH}{uuid.uuid4().hex[:8]}"
        ask = [*allowed, made_up] if await robots.allows(made_up) else allowed
        answers = await asyncio.gather(*(self._status(client, url) for url in ask))
        statuses = dict(zip(ask, answers, strict=True))
        made_up_status = statuses.pop(made_up, None)
        answers_everything = made_up_status is not None and 200 <= made_up_status < 300
        if answers_everything:
            log.info("competitor.discovery.answers_every_address", url=base_url)
        if base_url in statuses:
            home = statuses[base_url]
            if home is None or home == HTTPStatus.TOO_MANY_REQUESTS or home >= 500:
                raise SourceDiscoveryFailed()
        found = [
            (url, "website")
            for url, status in statuses.items()
            if status is not None
            and (url == base_url or not answers_everything)
            and self._exists(url == base_url, status)
        ]
        if not found:
            raise SourceDiscoveryFailed()
        pages = FoundPages(found)
        pages.guessed = True
        return pages

    @staticmethod
    def _exists(is_home: bool, status: int) -> bool:
        """The home page counts when the site answers, even to refuse a robot."""
        if is_home:
            return status not in (HTTPStatus.NOT_FOUND, HTTPStatus.GONE)
        return 200 <= status < 300

    async def _status(self, client: httpx.AsyncClient, url: str) -> int | None:
        """The answer's status without reading its body, or None for no answer."""
        try:
            async with client.stream("GET", url) as response:
                return response.status_code
        except (httpx.HTTPError, httpx.InvalidURL, UnsafeUrlError) as exc:
            log.info("competitor.discovery.page_unavailable", url=url, error=str(exc))
            return None

    async def _public_only(self, urls: list[str], robots: RobotsRules) -> list[str]:
        """
        The first MAX_PAGES public pages that robots.txt allows: others must
        never be given to a scraper.
        """
        public = []
        for url in urls:
            try:
                await self.ensure_safe(url)
            except UnsafeUrlError:
                log.warning("competitor.discovery.unsafe_page_dropped", url=url)
                continue
            if not await robots.allows(url):
                log.info("competitor.discovery.forbidden_page_dropped", url=url)
                continue
            public.append(url)
            if len(public) == MAX_PAGES:
                break
        return public

    async def _from_sitemaps(
        self, base_url: str, deadline: float, scan_deadline: float
    ) -> list[str]:
        """Ranked candidates from every page the sitemaps list."""
        try:
            return await asyncio.to_thread(
                self._walk_sitemaps, base_url, deadline, scan_deadline
            )
        except Exception as exc:  # usp raises many unrelated types on malformed sites
            log.info(
                "competitor.discovery.sitemap_unavailable", url=base_url, error=str(exc)
            )
            return []

    def _walk_sitemaps(
        self, base_url: str, deadline: float, scan_deadline: float
    ) -> list[str]:
        transport = SafeTransport(
            self.resolver,
            self.transport
            or httpx.HTTPTransport(limits=httpx.Limits(max_keepalive_connections=0)),
        )
        with httpx.Client(
            transport=transport,
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=True,
            max_redirects=MAX_REDIRECTS,
            trust_env=False,
        ) as client:
            tree = sitemap_tree_for_homepage(
                base_url, web_client=_SitemapWebClient(client, deadline)
            )
            pages = islice(tree.all_pages(), MAX_SCANNED_PAGES)
            in_time = takewhile(lambda _: time.monotonic() < scan_deadline, pages)
            # Only the site's own pages are ranked, so another domain's cannot
            # take a place, and is never contacted (R-SIT-5, R-SIT-6).
            own = own_pages((page.url for page in in_time), base_url)
            return rank_pages(own, base_url, MAX_CANDIDATES)

    async def _from_llms_txt(
        self, client: httpx.AsyncClient, base_url: str
    ) -> list[str]:
        """
        The addresses the site lists for AI tools: links in the usual Markdown
        form, relative ones resolved against the site, and bare addresses.
        Only the first MAX_LLMS_BYTES are read.
        """
        content = bytearray()
        try:
            async with client.stream("GET", f"{base_url}/llms.txt") as response:
                if response.status_code != HTTPStatus.OK:
                    return []
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) >= MAX_LLMS_BYTES:
                        break
        except (httpx.HTTPError, httpx.InvalidURL, UnsafeUrlError) as exc:
            log.info(
                "competitor.discovery.llms_txt_unavailable",
                url=base_url,
                error=str(exc),
            )
            return []
        text = bytes(content[:MAX_LLMS_BYTES]).decode("utf-8", errors="replace")
        if len(content) >= MAX_LLMS_BYTES:
            text = text.rpartition("\n")[0]  # the last line may be cut short
        return llms_addresses(text, base_url)
