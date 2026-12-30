"""
Which pages of a user's product site research reads (spec 015.3). They are
chosen by the same discovery as a competitor's, kept for a day, and fetched
only through the safe client, which checks every address again.
"""

import hashlib
import uuid
from typing import Protocol

from src.competitors.exceptions import SiteForbidsDiscovery, SourceDiscoveryFailed
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.providers.redis_client import RedisClient

log = get_logger(__name__)


class Discovery(Protocol):
    async def discover(self, base_url: str) -> list[tuple[str, str]]: ...


def _key(product_id: uuid.UUID, website: str) -> str:
    """The product by its uuid; the address only as a hash, so a new one starts over."""
    digest = hashlib.sha256(website.encode()).hexdigest()[:16]
    return f"product_pages:{product_id}:{digest}"


class ProductSiteReader:
    def __init__(self, discovery: Discovery, cache: RedisClient) -> None:
        self.discovery = discovery
        self.cache = cache

    async def pages(self, product_id: uuid.UUID, website: str) -> list[str]:
        """
        The first PRODUCT_PAGE_LIMIT pages of the site, most useful first. Raises
        ServiceError when none can be found; nothing is cached then.
        """
        key = _key(product_id, website)
        cached = await self.cache.get(key)
        if isinstance(cached, list) and cached:
            return cached
        try:
            found = await self.discovery.discover(website)
        except (SourceDiscoveryFailed, SiteForbidsDiscovery) as exc:
            log.info("product.site.not_found", reason=type(exc).__name__)
            raise ServiceError("The product's website cannot be read") from exc
        urls = [url for url, _ in found][: settings.PRODUCT_PAGE_LIMIT]
        if not urls:
            raise ServiceError("The product's website has no page to read")
        await self.cache.set(key, urls, ttl=settings.PRODUCT_PAGES_TTL)
        return urls
