"""
Access and refresh tokens tied to a session in Redis, so that signing out
cancels both. Users and admins share this; their token types differ, so one
kind is never accepted as the other.
"""

import uuid

from src.auth.config import auth_settings
from src.auth.exceptions import InvalidToken
from src.auth.redis import RedisService
from src.auth.security import create_access_token, create_refresh_token, decode_token

USER = "user"
ADMIN = "admin"
SECONDS_PER_DAY = 86_400


def token_type(kind: str, account: str) -> str:
    """`access` and `refresh` for users, `admin_access` and so on for admins."""
    return kind if account == USER else f"{account}_{kind}"


def subject(account: str, account_id: object) -> str:
    return f"{account}:{account_id}"


def _build_pair(account: str, claims: dict) -> tuple[dict[str, str], str]:
    refresh = create_refresh_token(claims, token_type=token_type("refresh", account))
    payload = decode_token(refresh)
    if not payload:
        raise InvalidToken()
    access = create_access_token(claims, token_type=token_type("access", account))
    return {"access": access, "refresh": refresh}, payload["jti"]


def _lifetime() -> int:
    return auth_settings.REFRESH_TOKEN_EXPIRY * SECONDS_PER_DAY


async def open_session(
    account: str, account_id: object, email: str, redis: RedisService
) -> dict[str, str]:
    sid = str(uuid.uuid4())
    claims = {"email": email, "user_id": str(account_id), "sid": sid}
    tokens, jti = _build_pair(account, claims)
    await redis.start_session(subject(account, account_id), sid, jti, _lifetime())
    return tokens


async def rotate_session(
    account: str, token_data: dict, email: str, redis: RedisService
) -> dict[str, str]:
    """Only the request that replaces the current token gets a new pair."""
    user_id, sid = token_data["user"]["user_id"], token_data["user"]["sid"]
    tokens, jti = _build_pair(account, {"email": email, "user_id": user_id, "sid": sid})
    if not await redis.rotate_session(
        subject(account, user_id), sid, token_data["jti"], jti, _lifetime()
    ):
        raise InvalidToken()
    return tokens
