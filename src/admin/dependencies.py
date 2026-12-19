"""Dependencies for admin routes."""

from typing import Annotated

from fastapi import Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.auth_service import AdminAuthService
from src.admin.models import AdminUser
from src.admin.service import AdminService
from src.admin.users_service import AdminUserService
from src.auth.dependencies import TokenBearer, get_redis
from src.auth.exceptions import AccessTokenRequired, RefreshTokenRequired
from src.auth.redis import RedisService
from src.db.database import get_session
from src.exceptions import InsufficientPermission


class AdminAccessTokenBearer(TokenBearer):
    token_type = "admin_access"
    wrong_type = AccessTokenRequired


class AdminRefreshTokenBearer(TokenBearer):
    token_type = "admin_refresh"
    wrong_type = RefreshTokenRequired


admin_access_token = AdminAccessTokenBearer()
admin_refresh_token = AdminRefreshTokenBearer()


def get_admin_service() -> AdminService:
    return AdminService()


def get_admin_user_service() -> AdminUserService:
    return AdminUserService()


def get_admin_auth_service() -> AdminAuthService:
    return AdminAuthService()


async def get_current_admin(
    token_data: Annotated[dict, Depends(admin_access_token)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[AdminAuthService, Depends(get_admin_auth_service)],
    redis: Annotated[RedisService, Depends(get_redis)],
) -> AdminUser:
    return await service.authenticate(token_data, session, redis)


def require_superuser(
    admin: Annotated[AdminUser, Depends(get_current_admin)],
) -> AdminUser:
    if not admin.is_superuser:
        raise InsufficientPermission()
    return admin
