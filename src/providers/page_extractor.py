"""
The text of a web page: fetched directly and extracted with trafilatura, with
Firecrawl as the backup (R-PIP-3).

Every address, including each redirect, must be public (R-PIP-5) and allowed by
robots.txt before it is requested. The text returned is untrusted: it must pass
the input guards before any model sees it.
"""

import asyncio
from dataclasses import dataclass
from typing import Protocol

import httpx
import trafilatura

from src.agent.input_guards import MIN_CONTENT_CHARS
from src.config import settings
from src.custom_logging import get_logger
from src.providers.robots import RobotsRules
from src.providers.safe_http import (
    Resolver,
    SafeAsyncTransport,
    UnsafeUrlError,
    check_url,
    resolve_host,
)

log = get_logger(__name__)

MAX_REDIRECTS = 5
# Missing or behind a login: the backup would spend a credit for nothing.
HOPELESS_STATUS_CODES = {401, 404, 410}
READABLE_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")


class Scraper(Protocol):
    async def scrape(self, url: str) -> str | None: ...


@dataclass(frozen=True)
class _Attempt:
    """The text, or else the address worth giving to the backup (if any)."""

    text: str | None = None
    backup_url: str | None = None


class WebPageExtractor:
    def __init__(
        self,
        firecrawl: Scraper,
        resolver: Resolver = resolve_host,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.firecrawl = firecrawl
        self.resolver = resolver
        self.client = httpx.AsyncClient(
            transport=SafeAsyncTransport(
                resolver,
                transport
                or httpx.AsyncHTTPTransport(
                    limits=httpx.Limits(max_keepalive_connections=0)
                ),
            ),
            headers={"User-Agent": settings.CRAWLER_USER_AGENT},
            timeout=settings.PAGE_TIMEOUT_SECONDS,
            max_redirects=MAX_REDIRECTS,
            trust_env=False,
        )
        self.robots = RobotsRules(self.client)
        self._slots = asyncio.Semaphore(settings.PAGE_CONCURRENCY)

    async def extract(self, url: str, source_type: str = "website") -> str | None:
        """`source_type` is for the cache in front of this class."""
        async with self._slots:
            attempt = await self._read_directly(url)
            if attempt.backup_url is None:
                return attempt.text
            try:
                await asyncio.to_thread(check_url, attempt.backup_url, self.resolver)
            except UnsafeUrlError:
                return None
            return await self.firecrawl.scrape(attempt.backup_url)

    async def _read_directly(self, url: str) -> _Attempt:
        allowed: str | None = None  # the address robots.txt has cleared
        try:
            async with asyncio.timeout(settings.PAGE_TIMEOUT_SECONDS):
                # Redirects are followed by hand, so each hop is checked first.
                for _ in range(MAX_REDIRECTS + 1):
                    if not await self.robots.allows(url):
                        log.info("page.not_allowed", url=url)
                        return _Attempt()
                    allowed = url
                    async with self.client.stream("GET", url) as response:
                        if response.has_redirect_location:
                            location = response.headers["location"]
                            url, allowed = str(httpx.URL(url).join(location)), None
                            continue
                        if response.status_code in HOPELESS_STATUS_CODES:
                            return _Attempt()
                        if response.status_code != httpx.codes.OK:
                            return _Attempt(backup_url=url)
                        content = await self._read_body(response)
                    if content is None:
                        return _Attempt()
                    text = await asyncio.to_thread(
                        trafilatura.extract,
                        content,
                        url=url,
                        include_comments=False,
                        include_tables=True,
                    )
                    if text and len(text.strip()) >= MIN_CONTENT_CHARS:
                        return _Attempt(text=text)
                    return _Attempt(backup_url=url)
                return _Attempt()
        except (UnsafeUrlError, httpx.InvalidURL) as exc:
            log.warning("page.unsafe_address", url=url, error=str(exc))
            return _Attempt()
        except (httpx.HTTPError, TimeoutError) as exc:
            log.info("page.fetch_failed", url=url, error=type(exc).__name__)
            return _Attempt(backup_url=allowed)

    async def _read_body(self, response: httpx.Response) -> bytes | None:
        """None for a file that is not a page, or one too large to handle."""
        content_type = response.headers.get("content-type", "text/html").lower()
        if not content_type.startswith(READABLE_CONTENT_TYPES):
            return None
        content = bytearray()
        async for chunk in response.aiter_bytes():
            content.extend(chunk)
            if len(content) > settings.MAX_PAGE_BYTES:
                log.info("page.too_large", url=str(response.url))
                return None
        return bytes(content)

    async def close(self) -> None:
        await self.client.aclose()
