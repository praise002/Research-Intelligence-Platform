"""Spec 015.3: which pages of a product's site research reads, and the cache of them."""

import uuid

import pytest

from src.competitors.exceptions import SiteForbidsDiscovery, SourceDiscoveryFailed
from src.exceptions import ServiceError
from src.providers.redis_client import RedisClient

PRODUCT = uuid.uuid4()
SITE = "https://usesupportiq.com"


class Discovery:
    """Stands in for SiteDiscovery: what it finds, or why it cannot."""

    def __init__(self, found=None, error: Exception | None = None) -> None:
        self.found = found or [
            (f"{SITE}/{name}", "website")
            for name in ("", "pricing", "features", "blog", "about")
        ]
        self.error = error
        self.calls: list[str] = []

    async def discover(self, base_url: str):
        self.calls.append(base_url)
        if self.error:
            raise self.error
        return self.found


@pytest.fixture
def reader_for(redis_client):
    from src.products.site import ProductSiteReader

    def build(discovery):
        return ProductSiteReader(discovery, RedisClient(redis_client))

    return build


async def test_reader_returns_at_most_three_pages_in_ranked_order(reader_for):
    """AC-PRD-13."""
    pages = await reader_for(Discovery()).pages(PRODUCT, SITE)

    assert pages == [f"{SITE}/", f"{SITE}/pricing", f"{SITE}/features"]


async def test_reader_asks_the_site_once_in_a_day(reader_for):
    """AC-PRD-13: the second run is served from the cache."""
    discovery = Discovery()
    reader = reader_for(discovery)

    first = await reader.pages(PRODUCT, SITE)
    second = await reader.pages(PRODUCT, SITE)

    assert first == second
    assert discovery.calls == [SITE]


async def test_reader_starts_again_when_the_address_changes(reader_for):
    """R-PRD-11."""
    discovery = Discovery()
    reader = reader_for(discovery)
    await reader.pages(PRODUCT, SITE)

    await reader.pages(PRODUCT, "https://new.example")

    assert discovery.calls == [SITE, "https://new.example"]


async def test_reader_keeps_each_product_apart(reader_for):
    discovery = Discovery()
    reader = reader_for(discovery)

    await reader.pages(PRODUCT, SITE)
    await reader.pages(uuid.uuid4(), SITE)

    assert discovery.calls == [SITE, SITE]


async def test_the_cache_key_names_the_product_by_uuid_and_hides_the_address(
    reader_for, redis_client
):
    """R-PRD-11."""
    await reader_for(Discovery()).pages(PRODUCT, SITE)

    keys = [key async for key in redis_client.scan_iter(f"*{PRODUCT}*")]

    assert len(keys) == 1
    assert "usesupportiq" not in keys[0]


@pytest.mark.parametrize("error", [SourceDiscoveryFailed(), SiteForbidsDiscovery()])
async def test_reader_fails_with_a_service_error_and_caches_nothing(
    reader_for, redis_client, error
):
    """R-PRD-12: the caller turns it into a warning."""
    discovery = Discovery(error=error)

    with pytest.raises(ServiceError):
        await reader_for(discovery).pages(PRODUCT, SITE)

    assert [key async for key in redis_client.scan_iter(f"*{PRODUCT}*")] == []
