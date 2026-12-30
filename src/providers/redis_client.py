"""
Redis connection and cache wrapper. Redis holds the caches, auth sessions and
rate limits; `lifespan` creates one client and everything shares it.

Cache key format: competitor_name + source_type + date (see src/utils/cache.py).
"""

import json
from typing import Any

from redis import asyncio as redis
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError, RedisError, TimeoutError

from src.custom_logging import get_logger
from src.exceptions import ServiceError

log = get_logger(__name__)


def create_redis(url: str) -> redis.Redis:
    """
    Accepts redis:// and rediss:// (Upstash). A hosted Redis closes idle
    connections, so each command checks health and reconnects.
    """
    return redis.from_url(
        url,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
        health_check_interval=30,
        retry=Retry(ExponentialBackoff(), 3),
        retry_on_error=[ConnectionError, TimeoutError],
    )


class RedisClient:
    """get/set/delete/exists with JSON values and TTLs."""

    def __init__(self, client: redis.Redis):
        self.redis = client

    async def get(self, key: str) -> Any | None:
        """
        Fetch and JSON-decode a cached value. Returns None on cache miss
        OR on Redis failure — a Redis outage should never crash a research
        job, just force a fresh fetch instead.
        """
        try:
            raw = await self.redis.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except RedisError as exc:
            log.error("redis.get.failed", key=key, error=str(exc))
            return None  # treat as cache miss, don't propagate — caching is an optimisation, not a dependency

    async def set(self, key: str, value: Any, ttl: int) -> bool:
        """
        JSON-encode and store a value with a TTL in seconds.

        USAGE:
            await redis_client.set(
                build_cache_key("grey", "website", today),
                extracted_content,
                ttl=settings.WEBSITE_CACHE_TTL,
            )
        """
        try:
            await self.redis.set(key, json.dumps(value), ex=ttl)
            return True
        except RedisError as exc:
            log.error("redis.set.failed", key=key, error=str(exc))
            return False  # caching failure should not block the pipeline

    async def delete(self, key: str) -> bool:
        """Remove a key — used when invalidating stale cache entries."""
        try:
            await self.redis.delete(key)
            return True
        except RedisError as exc:
            log.error("redis.delete.failed", key=key, error=str(exc))
            return False

    async def exists(self, key: str) -> bool:
        """Check if a key exists without fetching its value."""
        try:
            return bool(await self.redis.exists(key))
        except RedisError as exc:
            log.error("redis.exists.failed", key=key, error=str(exc))
            return False

    async def increment(self, key: str, ttl: int, amount: int = 1) -> int:
        """
        Atomically count `amount` more uses of `key`; a negative amount gives
        them back. The first use starts a window of `ttl` seconds, which later
        uses do not extend.

        Unlike get and set, a failure is raised: a limit must not fail open.
        """
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.set(key, 0, ex=ttl, nx=True)
                pipe.incrby(key, amount)
                _, count = await pipe.execute()
        except RedisError as exc:
            log.error("redis.increment.failed", key=key, error=str(exc))
            raise ServiceError("Rate limit check unavailable") from exc
        return count

    async def counter(self, key: str) -> tuple[int, int]:
        """
        A count and the seconds left of its window; (0, 0) when nothing is
        counted. A failure is raised, as for `increment`.
        """
        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.get(key)
                pipe.ttl(key)
                count, ttl = await pipe.execute()
        except RedisError as exc:
            log.error("redis.counter.failed", key=key, error=str(exc))
            raise ServiceError("Usage is unavailable") from exc
        return int(count or 0), max(ttl, 0)
