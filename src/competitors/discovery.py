"""
Page discovery for a competitor's website, a fallback chain:

  1. robots.txt and sitemaps, walked by ultimate-sitemap-parser (usp)
  2. llms.txt, a curated list of important pages
  3. Fixed common paths

Each step runs only if the previous one found nothing. The most useful pages of
a step are kept, as ranked in pipes.py.
"""

import asyncio
import time
from http import HTTPStatus
from itertools import islice, takewhile

import httpx
from usp.tree import sitemap_tree_for_homepage
from usp.web_client.abstract_client import (
    AbstractWebClient,
    AbstractWebClientSuccessResponse,
    WebClientErrorResponse,
)

from src.competitors.pipes import is_other_language, rank_pages
from src.config import settings
from src.custom_logging import get_logger
from src.providers.safe_http import (
    Resolver,
    SafeAsyncTransport,
    SafeTransport,
    UnsafeUrlError,
    check_url,
    resolve_host,
)

log = get_logger(__name__)

# Used only as the last-resort fallback.
FALLBACK_PATHS = ["/pricing", "/features", "/blog", "/about"]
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

    async def discover(self, base_url: str) -> list[tuple[str, str]]:
        """
        Return (url, source_type) pairs for the first step that finds public
        pages. The whole search shares one time limit, then falls back.
        """
        started = time.monotonic()
        deadline = started + self.timeout_seconds * SITEMAP_TIME_SHARE
        scan_deadline = started + self.timeout_seconds * SCAN_TIME_SHARE
        try:
            async with asyncio.timeout(self.timeout_seconds):
                urls = await self._public_only(
                    await self._from_sitemaps(base_url, deadline, scan_deadline)
                )
                if not urls:
                    listed = await self._from_llms_txt(base_url)
                    urls = await self._public_only(
                        rank_pages(listed, base_url, MAX_CANDIDATES)
                    )
        except TimeoutError:
            log.warning("competitor.discovery.timed_out", url=base_url)
            urls = []

        if urls:
            return [(url, "website") for url in urls]
        return self._fallback(base_url)

    def _fallback(self, base_url: str) -> list[tuple[str, str]]:
        log.warning("competitor.discovery.fallback_used", url=base_url)
        return [(f"{base_url}{path}", "website") for path in FALLBACK_PATHS]

    async def _public_only(self, urls: list[str]) -> list[str]:
        """
        The first MAX_PAGES public pages: others must never be given to a scraper.
        """
        public = []
        for url in urls:
            try:
                await self.ensure_safe(url)
            except UnsafeUrlError:
                log.warning("competitor.discovery.unsafe_page_dropped", url=url)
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
            return rank_pages((page.url for page in in_time), base_url, MAX_CANDIDATES)

    async def _from_llms_txt(self, base_url: str) -> list[str]:
        transport = SafeAsyncTransport(
            self.resolver,
            self.async_transport
            or httpx.AsyncHTTPTransport(
                limits=httpx.Limits(max_keepalive_connections=0)
            ),
        )
        try:
            async with httpx.AsyncClient(
                transport=transport,
                timeout=REQUEST_TIMEOUT_SECONDS,
                follow_redirects=True,
                max_redirects=MAX_REDIRECTS,
                trust_env=False,
            ) as client:
                response = await client.get(f"{base_url}/llms.txt")
        except (httpx.HTTPError, httpx.InvalidURL, UnsafeUrlError) as exc:
            log.info(
                "competitor.discovery.llms_txt_unavailable",
                url=base_url,
                error=str(exc),
            )
            return []
        if response.status_code != HTTPStatus.OK:
            return []
        lines = (line.strip() for line in response.text.splitlines())
        return [line for line in lines if line.startswith("http")]
