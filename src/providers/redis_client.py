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
            log.warning("redis.get.failed", key=key, error=str(exc))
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
            log.warning("redis.set.failed", key=key, error=str(exc))
            return False  # caching failure should not block the pipeline

    async def delete(self, key: str) -> bool:
        """Remove a key — used when invalidating stale cache entries."""
        try:
            await self.redis.delete(key)
            return True
        except RedisError as exc:
            log.warning("redis.delete.failed", key=key, error=str(exc))
            return False

    async def exists(self, key: str) -> bool:
        """Check if a key exists without fetching its value."""
        try:
            return bool(await self.redis.exists(key))
        except RedisError as exc:
            log.warning("redis.exists.failed", key=key, error=str(exc))
            return False

    async def increment(self, key: str, ttl: int) -> int:
        """
        Atomic increment with TTL — used for the on-demand research
        rate limiter (10 jobs/user/day, Section 13). First call sets
        the TTL; subsequent calls within the window just increment.

        USAGE:
            count = await redis_client.increment(f"rate_limit:{user_id}", ttl=86400)
            if count > settings.ON_DEMAND_JOBS_PER_DAY:
                raise RateLimitExceeded()
        """
        try:
            count = await self.redis.incr(key)  # type: ignore
            if count == 1:
                await self.redis.expire(key, ttl)
            return count
        except RedisError as exc:
            log.error("redis.increment.failed", key=key, error=str(exc))
            # Unlike get/set, a rate-limit check failing open is a real risk —
            # raise here so the caller decides whether to fail open or closed.
            raise ServiceError("Rate limit check unavailable") from exc
