"""R-PIP-6 and AC-PIP-4: search and page results are cached."""

from datetime import timedelta

import pytest
from sqlmodel import select

from src.config import settings
from src.exceptions import ServiceError
from src.providers.redis_client import RedisClient
from src.research.caching import CachedExtractor, CachedSearch
from src.research.models import QueryCacheEntry
from tests.integration.research.conftest import FakeEmbedder

# Similarity to "acme pricing": reordered 0.995, reworded 0.915, changes 0.865,
# funding 0.6. Real rewordings scored 0.917 to 0.927; related queries 0.865.
DIRECTIONS = {
    "acme pricing": (1.0, 0.0),
    "pricing of acme": (1.0, 0.1),
    "acme funding": (0.6, 0.8),
    "acme price list": (0.915, 0.4035),
    "acme price changes": (0.865, 0.5018),
}


class CountingSearch:
    def __init__(self) -> None:
        self.queries: list[str] = []
        self.error: Exception | None = None

    async def search(self, query, max_results=5, date_range="month", scope=None):
        if self.error:
            raise self.error
        self.queries.append(query)
        return [{"url": f"https://r.example/{len(self.queries)}", "title": query}]


class CountingExtractor:
    def __init__(self, text: str | None = "Page text") -> None:
        self.text = text
        self.urls: list[str] = []

    async def extract(self, url, source_type="website"):
        self.urls.append(url)
        return self.text


@pytest.fixture
def inner() -> CountingSearch:
    return CountingSearch()


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder(DIRECTIONS)


@pytest.fixture
def search(inner, embedder, redis_client, session_factory) -> CachedSearch:
    return CachedSearch(inner, RedisClient(redis_client), embedder, session_factory)


async def test_search_repeated_query_makes_no_external_call(search, inner, embedder):
    first = await search.search("acme pricing", scope="acme")
    embedder.calls.clear()

    assert await search.search("acme pricing", scope="acme") == first
    assert inner.queries == ["acme pricing"]
    assert embedder.calls == []


async def test_search_different_date_range_is_a_different_query(search, inner):
    await search.search("acme pricing", date_range="month", scope="acme")
    await search.search("acme pricing", date_range=None, scope="acme")

    assert len(inner.queries) == 2


async def test_search_similar_query_reuses_the_competitors_results(search, inner):
    first = await search.search("acme pricing", scope="acme")

    assert await search.search("pricing of acme", scope="acme") == first
    assert inner.queries == ["acme pricing"]


async def test_search_reworded_query_is_similar_enough(search, inner):
    await search.search("acme pricing", scope="acme")

    await search.search("acme price list", scope="acme")

    assert len(inner.queries) == 1


@pytest.mark.parametrize(
    ("query", "arguments"),
    [
        ("pricing of acme", {"scope": "another-competitor"}),
        ("pricing of acme", {"scope": "acme", "date_range": "year"}),
        ("pricing of acme", {"scope": "acme", "max_results": 9}),
        ("acme funding", {"scope": "acme"}),
        ("acme price changes", {"scope": "acme"}),
    ],
    ids=["other-competitor", "other-dates", "other-size", "not-similar", "related"],
)
async def test_search_does_not_reuse_unrelated_results(search, inner, query, arguments):
    await search.search("acme pricing", scope="acme")

    await search.search(query, **arguments)

    assert len(inner.queries) == 2


async def test_search_without_scope_skips_the_similar_query_cache(search, embedder):
    await search.search("acme pricing")

    assert embedder.calls == []


async def test_search_expired_entry_is_ignored_and_removed(
    search, inner, session_factory
):
    await search.search("acme pricing", scope="acme")
    async with session_factory() as session:
        entry = (await session.exec(select(QueryCacheEntry))).one()
        entry.created_at -= timedelta(seconds=settings.SEMANTIC_CACHE_TTL + 60)
        session.add(entry)
        await session.commit()

    await search.search("pricing of acme", scope="acme")

    assert len(inner.queries) == 2
    async with session_factory() as session:
        entries = (await session.exec(select(QueryCacheEntry))).all()
    assert [e.query for e in entries] == ["pricing of acme"]


async def test_search_embedding_failure_still_searches(search, inner, embedder):
    embedder.error = ServiceError("Embeddings are unavailable")

    assert await search.search("acme pricing", scope="acme")
    assert inner.queries == ["acme pricing"]


async def test_search_failure_is_not_cached(search, inner):
    inner.error = ServiceError("Search is unavailable")
    with pytest.raises(ServiceError):
        await search.search("acme pricing")
    inner.error = None

    assert await search.search("acme pricing")


@pytest.mark.parametrize(
    ("source_type", "ttl_setting"),
    [
        ("website", "WEBSITE_CACHE_TTL"),
        ("news", "NEWS_CACHE_TTL"),
        ("social", "NEWS_CACHE_TTL"),
        ("review", "NEWS_CACHE_TTL"),
    ],
)
async def test_extract_page_is_cached_for_its_type(
    redis_client, source_type, ttl_setting
):
    inner = CountingExtractor()
    pages = CachedExtractor(inner, RedisClient(redis_client))

    first = await pages.extract("https://acme.example/a", source_type)
    second = await pages.extract("https://acme.example/a", source_type)

    assert first == second == "Page text"
    assert inner.urls == ["https://acme.example/a"]
    [key] = await redis_client.keys("page:*")
    ttl = getattr(settings, ttl_setting)
    assert ttl - 60 < await redis_client.ttl(key) <= ttl


async def test_extract_unreadable_page_is_not_cached(redis_client):
    inner = CountingExtractor(None)
    pages = CachedExtractor(inner, RedisClient(redis_client))

    await pages.extract("https://acme.example/a")
    await pages.extract("https://acme.example/a")

    assert len(inner.urls) == 2
