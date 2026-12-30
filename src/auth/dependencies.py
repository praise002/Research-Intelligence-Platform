"""
FastAPI dependencies that extract and validate who is calling.

Imports services and security helpers, never routers.
"""

from typing import Annotated

import httpx
from authlib.common.errors import AuthlibBaseError
from fastapi import Depends, Request
from fastapi.security import HTTPBearer
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.exceptions import (
    AccessTokenRequired,
    InvalidToken,
    NotAuthenticated,
    RefreshTokenRequired,
    UserNotActive,
)
from src.auth.models import User
from src.auth.oauth_config import oauth
from src.auth.password_service import PasswordService
from src.auth.redis import RedisService
from src.auth.security import decode_token
from src.auth.service import AuthService
from src.custom_logging import get_logger
from src.db.database import get_session

log = get_logger(__name__)


def get_redis(request: Request) -> RedisService:
    return request.app.state.redis


def get_auth_service() -> AuthService:
    return AuthService()


class TokenBearer(HTTPBearer):
    """
    Reads a JWT of one type from the Authorization header.

    `auto_error=False` lets us raise our own 401 instead of FastAPI's default.
    """

    token_type: str
    wrong_type: type[Exception]

    def __init__(self) -> None:
        super().__init__(auto_error=False)

    async def __call__(self, request: Request) -> dict:
        credentials = await super().__call__(request)
        if credentials is None:
            raise NotAuthenticated()
        token_data = decode_token(credentials.credentials)
        if token_data is None:
            raise InvalidToken()
        if token_data.get("token_type") != self.token_type:
            raise self.wrong_type()
        claims = token_data.get("user", {})
        if not (token_data.get("jti") and claims.get("user_id") and claims.get("sid")):
            raise InvalidToken()
        return token_data


class AccessTokenBearer(TokenBearer):
    """Whether its session is still open is checked by the caller."""

    token_type = "access"
    wrong_type = AccessTokenRequired


class RefreshTokenBearer(TokenBearer):
    token_type = "refresh"
    wrong_type = RefreshTokenRequired


access_token_bearer = AccessTokenBearer()
refresh_token_bearer = RefreshTokenBearer()


async def valid_refresh_token(
    token_data: Annotated[dict, Depends(refresh_token_bearer)],
    service: Annotated[AuthService, Depends(get_auth_service)],
    redis: Annotated[RedisService, Depends(get_redis)],
) -> dict:
    """The current refresh token of an open session."""
    if not await service.is_refresh_current(token_data, redis):
        raise InvalidToken()
    return token_data


async def get_current_user(
    token_data: Annotated[dict, Depends(access_token_bearer)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[AuthService, Depends(get_auth_service)],
    redis: Annotated[RedisService, Depends(get_redis)],
) -> User:
    if not await service.is_session_active(token_data, redis):
        raise InvalidToken()
    user = await service.get_user(token_data["user"]["user_id"], session)
    if not user:
        raise NotAuthenticated()
    if not user.is_active:
        raise UserNotActive()
    return user


async def get_google_user(request: Request) -> dict:
    """
    Finish the OAuth exchange with Google and return the user's profile, or an
    empty one if that failed, so the callback can redirect with the error.
    """
    try:
        token = await oauth.google.authorize_access_token(request)
    except (AuthlibBaseError, httpx.HTTPError) as exc:
        log.warning("auth.google.exchange_failed", error=str(exc))
        return {}
    return token.get("userinfo") or {}


def get_password_service() -> PasswordService:
    return PasswordService()
