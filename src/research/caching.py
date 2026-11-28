"""
Caches in front of search and page extraction (R-PIP-6), so repeated work costs
nothing. An exact repeat is answered from Redis. A new query that means nearly
the same as an earlier one about the same competitor is answered from pgvector.

A cache that fails is skipped: it never fails a run.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import SQLAlchemyError

from src.agent.clients import Embedder, PageExtractor, SearchClient
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.providers.redis_client import RedisClient
from src.research.dedup import SessionFactory
from src.research.models import QueryCacheEntry
from src.research.repository import QueryCacheRepository

log = get_logger(__name__)


def _key(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256(json.dumps(parts).encode()).hexdigest()
    return f"{prefix}:{digest}"


class CachedSearch:
    def __init__(
        self,
        inner: SearchClient,
        redis: RedisClient,
        embedder: Embedder,
        session_factory: SessionFactory,
        repo: QueryCacheRepository | None = None,
    ) -> None:
        self.inner = inner
        self.redis = redis
        self.embedder = embedder
        self.session_factory = session_factory
        self.repo = repo or QueryCacheRepository()

    async def search(
        self,
        query: str,
        max_results: int = 5,
        date_range: str | None = "month",
        scope: str | None = None,
    ) -> list[dict]:
        """`scope` names the competitor; without it only exact repeats are reused."""
        params = f"{date_range}:{max_results}"
        key = _key("search", query, params)
        cached = await self.redis.get(key)
        if cached is not None:
            log.info("cache.search.hit", query=query)
            return cached

        embedding = await self._embed(query) if scope else None
        if scope and embedding:
            similar = await self._similar(scope, params, embedding)
            if similar is not None:
                results, remaining = similar
                await self.redis.set(key, results, ttl=remaining)
                return results

        results = await self.inner.search(query, max_results, date_range)
        # Results limited to recent dates go stale sooner.
        ttl = settings.NEWS_CACHE_TTL if date_range else settings.WEBSITE_CACHE_TTL
        await self.redis.set(key, results, ttl=ttl)
        if scope and embedding:
            await self._remember(
                QueryCacheEntry(
                    scope=scope,
                    params=params,
                    query=query,
                    embedding=embedding,
                    results=results,
                )
            )
        return results

    async def _embed(self, query: str) -> list[float] | None:
        try:
            [embedding] = await self.embedder.embed([query])
        except ServiceError:
            return None
        return embedding

    async def _similar(
        self, scope: str, params: str, embedding: list[float]
    ) -> tuple[list[dict], int] | None:
        """The results of a similar query, and the seconds they stay valid."""
        now = datetime.now(UTC)
        lifetime = timedelta(seconds=settings.SEMANTIC_CACHE_TTL)
        try:
            async with self.session_factory() as session:
                found = await self.repo.most_similar(
                    scope, params, embedding, now - lifetime, session
                )
        except (SQLAlchemyError, OSError) as exc:
            log.warning("cache.query.unavailable", error=str(exc))
            return None
        if found is None or found[1] < settings.SEMANTIC_CACHE_THRESHOLD:
            return None
        entry, similarity = found
        log.info("cache.query.hit", similar_to=entry.query, similarity=similarity)
        remaining = (entry.created_at + lifetime - now).total_seconds()
        return entry.results, max(int(remaining), 1)

    async def _remember(self, entry: QueryCacheEntry) -> None:
        cutoff = datetime.now(UTC) - timedelta(seconds=settings.SEMANTIC_CACHE_TTL)
        try:
            async with self.session_factory() as session:
                await self.repo.delete_older_than(cutoff, session)
                await self.repo.add(entry, session)
                await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            log.warning("cache.query.not_saved", error=str(exc))


class CachedExtractor:
    """
    Page text is cached as fetched, before the input guards, which run on every
    use. A page that could not be read is tried again next time.
    """

    def __init__(self, inner: PageExtractor, redis: RedisClient) -> None:
        self.inner = inner
        self.redis = redis

    async def extract(self, url: str, source_type: str = "website") -> str | None:
        key = _key("page", url)
        cached = await self.redis.get(key)
        if cached is not None:
            log.info("cache.page.hit", url=url)
            return cached
        text = await self.inner.extract(url, source_type)
        if text:
            ttl = (
                settings.WEBSITE_CACHE_TTL
                if source_type == "website"
                else settings.NEWS_CACHE_TTL
            )
            await self.redis.set(key, text, ttl=ttl)
        return text
