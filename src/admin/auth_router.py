"""Admin sign-in, apart from user sign-in. Admin accounts have no self-service."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.auth_service import AdminAuthService
from src.admin.dependencies import (
    admin_refresh_token,
    get_admin_auth_service,
    get_current_admin,
)
from src.admin.models import AdminUser
from src.audit.dependencies import get_client_info
from src.audit.recorder import ClientInfo
from src.auth.dependencies import get_redis
from src.auth.redis import RedisService
from src.auth.schemas import ChangePasswordRequest, LoginRequest, TokenPairData
from src.db.database import get_session
from src.rate_limit import rate_limit
from src.schemas import ApiResponse, ErrorResponse, ValidationErrorResponse

router = APIRouter()

Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[AdminAuthService, Depends(get_admin_auth_service)]
Redis = Annotated[RedisService, Depends(get_redis)]
RefreshToken = Annotated[dict, Depends(admin_refresh_token)]
CurrentAdmin = Annotated[AdminUser, Depends(get_current_admin)]
Client = Annotated[ClientInfo, Depends(get_client_info)]

_errors = {
    401: {"model": ErrorResponse, "description": "Wrong credentials or invalid token"},
    403: {"model": ErrorResponse, "description": "Account deactivated"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}


@router.post(
    "/login",
    response_model=ApiResponse[TokenPairData],
    summary="Sign in as an admin",
    description=(
        "Admin accounts are separate from user accounts. Limited to 5 a minute "
        "per address."
    ),
    responses={
        **_errors,
        429: {"model": ErrorResponse, "description": "Too many requests"},
    },
    dependencies=[Depends(rate_limit("admin_login", 5))],
)
async def login(
    body: LoginRequest,
    session: Session,
    service: Service,
    redis: Redis,
    client: Client,
) -> ApiResponse[TokenPairData]:
    tokens = await service.login(body.email, body.password, session, redis, client)
    return ApiResponse(message="Signed in successfully", data=tokens)


@router.post(
    "/refresh",
    response_model=ApiResponse[TokenPairData],
    summary="Refresh admin tokens",
    description="Exchange an admin refresh token for a new pair. Each token works once.",
    responses=_errors,
    dependencies=[Depends(rate_limit("auth"))],
)
async def refresh(
    token_data: RefreshToken, session: Session, service: Service, redis: Redis
) -> ApiResponse[TokenPairData]:
    tokens = await service.refresh(token_data, session, redis)
    return ApiResponse(message="Token refreshed successfully", data=tokens)


@router.post(
    "/logout",
    response_model=ApiResponse[None],
    summary="Sign an admin out of this device",
    description="Send the refresh token in the Authorization header.",
    responses=_errors,
)
async def logout(
    token_data: RefreshToken,
    session: Session,
    service: Service,
    redis: Redis,
    client: Client,
) -> ApiResponse[None]:
    await service.logout(token_data, session, redis, client)
    return ApiResponse(message="Logged out successfully")


@router.post(
    "/logout-all",
    response_model=ApiResponse[None],
    summary="Sign an admin out everywhere",
    description="End every session of the signed-in admin.",
    responses=_errors,
)
async def logout_all(
    admin: CurrentAdmin,
    session: Session,
    service: Service,
    redis: Redis,
    client: Client,
) -> ApiResponse[None]:
    await service.logout_all(admin, session, redis, client)
    return ApiResponse(message="Logged out of all devices successfully")


@router.post(
    "/change-password",
    response_model=ApiResponse[TokenPairData],
    summary="Change the admin password",
    description="Needs the current password. Other sessions end.",
    responses=_errors,
    dependencies=[Depends(rate_limit("admin_change", 5))],
)
async def change_password(
    body: ChangePasswordRequest,
    admin: CurrentAdmin,
    session: Session,
    service: Service,
    redis: Redis,
    client: Client,
) -> ApiResponse[TokenPairData]:
    tokens = await service.change_password(
        admin, body.current_password, body.new_password, session, redis, client
    )
    return ApiResponse(message="Password changed", data=tokens)
