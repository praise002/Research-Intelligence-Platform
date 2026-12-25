import hashlib
import json
import secrets
from dataclasses import dataclass

from redis import asyncio as aioredis

LOGIN_CODE_TTL_SECONDS = 60
RESET_TOKEN_TTL_SECONDS = 600

# Replace a session's refresh token only if the caller still holds the current one.
_ROTATE_SESSION = """
if redis.call('HGET', KEYS[1], ARGV[1]) ~= ARGV[2] then
  return 0
end
redis.call('HSET', KEYS[1], ARGV[1], ARGV[3])
redis.call('EXPIRE', KEYS[1], ARGV[4])
return 1
"""

# One step, so two requests cannot both get a send slot.
_ACQUIRE_SEND = """
if redis.call('EXISTS', KEYS[1]) == 1 or redis.call('EXISTS', KEYS[2]) == 1 then
  return 0
end
if tonumber(redis.call('GET', KEYS[3]) or '0') >= tonumber(ARGV[1]) then
  return 0
end
if redis.call('INCR', KEYS[3]) == 1 then
  redis.call('EXPIRE', KEYS[3], ARGV[2])
end
redis.call('SET', KEYS[2], '1', 'EX', ARGV[3])
return 1
"""

# One step, so parallel guesses cannot outrun the attempt limit.
_VERIFY_CODE = """
if redis.call('EXISTS', KEYS[1]) == 1 then
  return 0
end
local stored = redis.call('GET', KEYS[2])
if not stored then
  return 0
end
if stored == ARGV[1] then
  redis.call('DEL', KEYS[2], KEYS[3], KEYS[4], KEYS[5])
  return 1
end
local attempts = redis.call('INCR', KEYS[3])
if attempts == 1 then
  redis.call('EXPIRE', KEYS[3], ARGV[2])
end
if attempts >= tonumber(ARGV[3]) then
  redis.call('SET', KEYS[1], '1', 'EX', ARGV[4])
end
return 0
"""


@dataclass(frozen=True)
class CodePolicy:
    expiry_seconds: int = 600
    cooldown_seconds: int = 120
    sends_per_window: int = 4  # the first and 3 resends
    send_window_seconds: int = 3600
    max_attempts: int = 5
    attempt_window_seconds: int = 3600
    lock_seconds: int = 3600


CODE_POLICY = CodePolicy()


class RedisService:
    """
    Sign-in sessions, emailed codes and other short-lived values.

    A subject names one account, such as `user:<id>` or `admin:<id>`. Its hash
    maps each session ID to the ID of that session's current refresh token.
    """

    def __init__(self, client: aioredis.Redis):
        self.client = client

    async def start_session(
        self, subject: str, sid: str, jti: str, expiry_seconds: int
    ) -> None:
        key = f"sessions:{subject}"
        async with self.client.pipeline(transaction=True) as pipe:
            pipe.hset(key, sid, jti)
            pipe.expire(key, expiry_seconds)
            await pipe.execute()

    async def rotate_session(
        self, subject: str, sid: str, old_jti: str, new_jti: str, expiry_seconds: int
    ) -> bool:
        """Return True only for the caller that actually replaced the token."""
        return bool(
            await self.client.eval(  # type: ignore[misc]
                _ROTATE_SESSION,
                1,
                f"sessions:{subject}",
                sid,
                old_jti,
                new_jti,
                expiry_seconds,
            )
        )

    async def has_session(self, subject: str, sid: str) -> bool:
        return bool(await self.client.hexists(f"sessions:{subject}", sid))  # type: ignore[misc]

    async def current_refresh_jti(self, subject: str, sid: str) -> str | None:
        return await self.client.hget(f"sessions:{subject}", sid)  # type: ignore[misc]

    async def end_session(self, subject: str, sid: str) -> None:
        await self.client.hdel(f"sessions:{subject}", sid)  # type: ignore[misc]

    async def end_all_sessions(self, subject: str) -> None:
        await self.client.delete(f"sessions:{subject}")

    @staticmethod
    def _code_keys(purpose: str, email: str) -> list[str]:
        """The lock and the send limits are shared between purposes."""
        return [
            f"otp:locked:{email}",
            f"otp:{purpose}:{email}",
            f"otp:attempts:{email}",
            f"otp:cooldown:{email}",
            f"otp:sends:{email}",
        ]

    async def acquire_code_send(self, email: str) -> bool:
        """False while locked, cooling down or over the hourly limit."""
        locked, _, _, cooldown, sends = self._code_keys("", email)
        return bool(
            await self.client.eval(  # type: ignore[misc]
                _ACQUIRE_SEND,
                3,
                locked,
                cooldown,
                sends,
                CODE_POLICY.sends_per_window,
                CODE_POLICY.send_window_seconds,
                CODE_POLICY.cooldown_seconds,
            )
        )

    async def create_code(self, purpose: str, email: str) -> str:
        """A new 6-digit code, replacing any earlier one for this purpose."""
        code = str(secrets.randbelow(900_000) + 100_000)
        await self.client.set(
            f"otp:{purpose}:{email}", code, ex=CODE_POLICY.expiry_seconds
        )
        return code

    async def consume_code(self, purpose: str, email: str, code: int) -> bool:
        """True once for the right code. A wrong one counts towards the lock."""
        return bool(
            await self.client.eval(  # type: ignore[misc]
                _VERIFY_CODE,
                5,
                *self._code_keys(purpose, email),
                str(code),
                CODE_POLICY.attempt_window_seconds,
                CODE_POLICY.max_attempts,
                CODE_POLICY.lock_seconds,
            )
        )

    @staticmethod
    def _reset_key(token: str) -> str:
        return f"reset_token:{hashlib.sha256(token.encode()).hexdigest()}"

    async def create_reset_token(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        await self.client.set(
            self._reset_key(token), user_id, ex=RESET_TOKEN_TTL_SECONDS
        )
        return token

    async def pop_reset_token(self, token: str) -> str | None:
        """Read and delete in one step, so a token works once."""
        return await self.client.getdel(self._reset_key(token))

    async def create_login_code(self, tokens: dict[str, str | bool]) -> str:
        """Hold tokens briefly under a random code, so they never appear in a URL."""
        code = secrets.token_urlsafe(32)
        await self.client.set(
            f"login_code:{code}", json.dumps(tokens), ex=LOGIN_CODE_TTL_SECONDS
        )
        return code

    async def pop_login_code(self, code: str) -> dict[str, str | bool] | None:
        """Read and delete in one step, so a code works once."""
        raw = await self.client.getdel(f"login_code:{code}")
        return json.loads(raw) if raw else None
