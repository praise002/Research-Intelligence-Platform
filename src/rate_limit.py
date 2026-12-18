"""
Fixed-window rate limit counted in Redis, so every serverless instance shares
one count.
"""

import os
from collections.abc import Awaitable, Callable

from fastapi import Request

from src.config import settings
from src.exceptions import RateLimitExceeded

WINDOW_SECONDS = 60


def client_address(request: Request) -> str:
    # Vercel sets this header itself; elsewhere a client could forge it.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and os.environ.get("VERCEL"):
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(
    scope: str, limit: int | None = None
) -> Callable[[Request], Awaitable[None]]:
    """`limit` per minute and address; the sign-in default if none is given."""

    async def enforce(request: Request) -> None:
        redis = request.app.state.redis_client
        key = f"rate_limit:{scope}:{client_address(request)}"
        async with redis.pipeline(transaction=True) as pipe:
            pipe.set(key, 0, ex=WINDOW_SECONDS, nx=True)
            pipe.incr(key)
            _, count = await pipe.execute()
        if count > (limit or settings.AUTH_RATE_LIMIT_PER_MINUTE):
            raise RateLimitExceeded()

    return enforce
