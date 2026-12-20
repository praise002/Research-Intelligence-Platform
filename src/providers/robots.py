"""
robots.txt rules, read once per site (R-PIP-3). Following RFC 9309, a missing
file allows everything and an unreachable one allows nothing. A site that
refuses the request (401, 403, 429) is also treated as closed.
"""

import asyncio

import httpx
from protego import Protego

from src.config import settings
from src.custom_logging import get_logger
from src.providers.safe_http import UnsafeUrlError

log = get_logger(__name__)

MAX_ROBOTS_BYTES = 500_000  # RFC 9309 asks for at least 500 KiB to be read
REFUSED_STATUS_CODES = {401, 403, 429}


class RobotsRules:
    def __init__(self, client: httpx.AsyncClient) -> None:
        """`client` must use a safe transport: the addresses come from outside."""
        self.client = client
        self._sites: dict[str, asyncio.Task[Protego | None]] = {}
        self._down: set[str] = set()

    @staticmethod
    def _origin(url: str) -> str:
        parsed = httpx.URL(url)
        return f"{parsed.scheme}://{parsed.netloc.decode('ascii')}"

    async def _rules(self, url: str) -> Protego | None:
        origin = self._origin(url)
        if origin not in self._sites:
            self._sites[origin] = asyncio.create_task(self._load(origin))
        # Shielded: one page timing out must not cancel the load others await.
        return await asyncio.shield(self._sites[origin])

    async def allows(self, url: str) -> bool:
        rules = await self._rules(url)
        return rules is not None and rules.can_fetch(url, settings.CRAWLER_USER_AGENT)

    async def aclose(self) -> None:
        """Stop loads still running, before the client they use is closed."""
        for task in self._sites.values():
            task.cancel()
        await asyncio.gather(*self._sites.values(), return_exceptions=True)

    async def is_down(self, url: str) -> bool:
        """
        Whether the site did not answer for its rules (no connection, 429 or
        5xx), as opposed to answering that it is closed. Trying again may help.
        """
        await self._rules(url)
        return self._origin(url) in self._down

    async def _load(self, origin: str) -> Protego | None:
        """The site's rules, or None when nothing may be fetched."""
        content = bytearray()
        try:
            async with asyncio.timeout(settings.PAGE_TIMEOUT_SECONDS):
                async with self.client.stream(
                    "GET", f"{origin}/robots.txt", follow_redirects=True
                ) as response:
                    status = response.status_code
                    if response.is_success:
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) >= MAX_ROBOTS_BYTES:
                                break
        except (httpx.HTTPError, httpx.InvalidURL, UnsafeUrlError, TimeoutError) as exc:
            log.info("robots.unreachable", site=origin, error=str(exc))
            self._down.add(origin)
            return None

        if 200 <= status < 300:
            text = bytes(content[:MAX_ROBOTS_BYTES]).decode("utf-8", errors="replace")
            return Protego.parse(text)
        if 400 <= status < 500 and status not in REFUSED_STATUS_CODES:
            return Protego.parse("")
        log.info("robots.refused", site=origin, status=status)
        if status == 429 or status >= 500:
            self._down.add(origin)
        return None
