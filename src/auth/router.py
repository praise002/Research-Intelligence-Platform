"""
HTTP layer for sign-in. Routes validate input, call one service method and wrap
the result.
"""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth import schema_examples as docs
from src.auth.config import auth_settings
from src.auth.dependencies import (
    get_auth_service,
    get_current_user,
    get_google_user,
    get_redis,
    valid_refresh_token,
)
from src.auth.models import User
from src.auth.oauth_config import oauth
from src.auth.redis import RedisService
from src.auth.schemas import LoginCodeRequest, TokenPairData
from src.auth.service import AuthService
from src.config import settings
from src.db.database import get_session
from src.mail import send_email_by_type
from src.rate_limit import rate_limit
from src.schemas import ApiResponse

router = APIRouter()
limited = Depends(rate_limit("auth"))

Service = Annotated[AuthService, Depends(get_auth_service)]
Redis = Annotated[RedisService, Depends(get_redis)]


@router.post(
    "/token/refresh",
    response_model=ApiResponse[TokenPairData],
    summary="Refresh tokens",
    description="Exchange a refresh token for a new pair. Each token works once.",
    responses=docs.REFRESH_TOKEN_RESPONSES,
    dependencies=[limited],
)
async def refresh_token(
    token_data: Annotated[dict, Depends(valid_refresh_token)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Service,
    redis: Redis,
) -> ApiResponse[TokenPairData]:
    tokens = await service.refresh(token_data, session, redis)
    return ApiResponse(message="Token refreshed successfully", data=tokens)


@router.post(
    "/token/exchange",
    response_model=ApiResponse[TokenPairData],
    summary="Collect tokens after sign-in",
    description="Trade the one-time code from the sign-in redirect for tokens.",
    responses=docs.EXCHANGE_RESPONSES,
    dependencies=[limited],
)
async def exchange_login_code(
    body: LoginCodeRequest, service: Service, redis: Redis
) -> ApiResponse[TokenPairData]:
    tokens = await service.exchange_login_code(body.code, redis)
    return ApiResponse(message="Signed in successfully", data=tokens)


@router.post(
    "/logout",
    response_model=ApiResponse[None],
    summary="Sign out of this device",
    description="Revoke the refresh token sent in the Authorization header.",
    responses=docs.LOGOUT_RESPONSES,
)
async def logout(
    token_data: Annotated[dict, Depends(valid_refresh_token)],
    service: Service,
    redis: Redis,
) -> ApiResponse[None]:
    await service.revoke_token(token_data["user"]["user_id"], token_data["jti"], redis)
    return ApiResponse(message="Logged out successfully")


@router.post(
    "/logout/all",
    response_model=ApiResponse[None],
    summary="Sign out everywhere",
    description="Revoke every refresh token of the signed-in user.",
    responses=docs.LOGOUT_ALL_RESPONSES,
)
async def logout_all(
    user: Annotated[User, Depends(get_current_user)], service: Service, redis: Redis
) -> ApiResponse[None]:
    await service.revoke_all_tokens(str(user.id), redis)
    return ApiResponse(message="Logged out of all devices successfully")


@router.get(
    "/google",
    status_code=status.HTTP_302_FOUND,
    summary="Sign in with Google",
    description=(
        "Redirects the browser to Google. Open the URL directly in a browser; "
        "Swagger UI cannot follow it."
    ),
    responses=docs.GOOGLE_RESPONSES,
    dependencies=[limited],
)
async def google_auth(request: Request):
    return await oauth.google.authorize_redirect(
        request, auth_settings.GOOGLE_REDIRECT_URI
    )


@router.get("/google/callback", include_in_schema=False, dependencies=[limited])
async def google_auth_callback(
    background_tasks: BackgroundTasks,
    profile: Annotated[dict, Depends(get_google_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Service,
    redis: Redis,
):
    result = await service.sign_in_with_google(profile, session, redis)
    if result.is_new:
        send_email_by_type(
            background_tasks, "welcome", result.user.email, result.user.first_name
        )
    query = urlencode({"code": result.code, "is_new": str(result.is_new).lower()})
    return RedirectResponse(f"{settings.FRONTEND_CALLBACK_URL}?{query}")
