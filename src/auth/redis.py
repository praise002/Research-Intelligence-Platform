import json
import secrets

from redis import asyncio as aioredis

LOGIN_CODE_TTL_SECONDS = 60


class RedisService:
    """Refresh-token sessions and one-time login codes."""

    def __init__(self, client: aioredis.Redis):
        self.client = client

    async def add_jti_to_user_sessions(
        self, user_id: str, jti: str, expiry_seconds: int
    ) -> None:
        """Add a token ID to the user's active sessions."""
        key = f"user_sessions:{user_id}"
        await self.client.sadd(key, jti)
        await self.client.expire(key, expiry_seconds)

    async def remove_jti_from_user_sessions(self, user_id: str, jti: str) -> bool:
        """Return True only for the caller that actually removed it."""
        return bool(await self.client.srem(f"user_sessions:{user_id}", jti))

    async def is_jti_in_user_sessions(self, user_id: str, jti: str) -> bool:
        return bool(await self.client.sismember(f"user_sessions:{user_id}", jti))

    async def delete_all_user_sessions(self, user_id: str) -> None:
        await self.client.delete(f"user_sessions:{user_id}")

    async def create_login_code(self, tokens: dict[str, str]) -> str:
        """Hold tokens briefly under a random code, so they never appear in a URL."""
        code = secrets.token_urlsafe(32)
        await self.client.set(
            f"login_code:{code}", json.dumps(tokens), ex=LOGIN_CODE_TTL_SECONDS
        )
        return code

    async def pop_login_code(self, code: str) -> dict[str, str] | None:
        """Read and delete in one step, so a code works once."""
        raw = await self.client.getdel(f"login_code:{code}")
        return json.loads(raw) if raw else None
