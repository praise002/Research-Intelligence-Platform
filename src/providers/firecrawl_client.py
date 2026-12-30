"""
Firecrawl: the backup for pages that cannot be read directly, such as ones that
need JavaScript.

The credits are treated as one-time, so each use is counted in Redis and calls
stop at FIRECRAWL_CREDIT_LIMIT. A call is made once, never retried.
"""

import httpx
from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.config import settings
from src.custom_logging import get_logger
from src.providers.usage import record_firecrawl_credit

log = get_logger(__name__)

FIRECRAWL_BASE_URL = "https://api.firecrawl.dev/v2"
CREDITS_KEY = "firecrawl:credits_used"


class FirecrawlClient:
    def __init__(
        self, redis: Redis, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.redis = redis
        self.client = httpx.AsyncClient(
            base_url=FIRECRAWL_BASE_URL,
            timeout=settings.FIRECRAWL_TIMEOUT,
            transport=transport,
        )

    async def scrape(self, url: str) -> str | None:
        """
        The page as markdown, or None. The caller must already have checked that
        the URL is public and that robots.txt allows it.
        """
        if not settings.FIRECRAWL_API_KEY or not await self._reserve_credit():
            return None

        try:
            response = await self.client.post(
                "/scrape",
                headers={"Authorization": f"Bearer {settings.FIRECRAWL_API_KEY}"},
                json={
                    "url": url,
                    "formats": ["markdown"],
                    "onlyMainContent": True,
                    "parsers": [],  # PDF parsing is billed per page
                },
            )
        except httpx.HTTPError as exc:
            # The page may still have been scraped and billed: keep it counted.
            record_firecrawl_credit()
            log.error("firecrawl.request.failed", url=url, error=str(exc))
            return None

        if response.status_code != httpx.codes.OK:
            log.error("firecrawl.request.refused", status=response.status_code)
            await self._release_credit()  # no document, so no charge
            return None

        record_firecrawl_credit()

        try:
            data = response.json()["data"]
            page_status = data.get("metadata", {}).get("statusCode") or 200
            markdown = data.get("markdown")
        except (ValueError, KeyError, TypeError, AttributeError):
            log.warning("firecrawl.response.unreadable", url=url)
            return None
        # An error page is still billed, but its text is not evidence.
        return (markdown or None) if page_status < 400 else None

    async def _reserve_credit(self) -> bool:
        """Counts a credit before spending it. Without a count, nothing is spent."""
        try:
            used = await self.redis.incr(CREDITS_KEY)
        except RedisError as exc:
            log.error("firecrawl.credits.uncountable", error=str(exc))
            return False
        if used > settings.FIRECRAWL_CREDIT_LIMIT:
            await self._release_credit()
            log.warning(
                "firecrawl.credits.limit_reached",
                limit=settings.FIRECRAWL_CREDIT_LIMIT,
            )
            return False
        log.info("firecrawl.credit.used", total=used)
        return True

    async def _release_credit(self) -> None:
        try:
            await self.redis.decr(CREDITS_KEY)
        except RedisError as exc:
            log.warning("firecrawl.credits.release_failed", error=str(exc))

    async def close(self) -> None:
        await self.client.aclose()
