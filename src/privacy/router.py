from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user, get_redis
from src.auth.models import User
from src.auth.redis import RedisService
from src.db.database import get_session
from src.privacy.dependencies import get_account_service
from src.privacy.schemas import AccountExport, DeletionRead
from src.privacy.service import AccountService
from src.schemas import ApiResponse, ErrorResponse

router = APIRouter()

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[AccountService, Depends(get_account_service)]
Redis = Annotated[RedisService, Depends(get_redis)]

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Account disabled"},
}


@router.get(
    "/export",
    response_model=ApiResponse[AccountExport],
    summary="Export my data",
    description=(
        "Your profile, schedule, products, competitors and their pages, research jobs, "
        "reports with ratings, and alerts, as one JSON file."
    ),
    responses=_errors,
)
async def export_account(
    response: Response, current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[AccountExport]:
    data = await service.export(current_user.id, session)
    response.headers["Content-Disposition"] = 'attachment; filename="arcip-export.json"'
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse(message="Data exported", data=data)


@router.delete(
    "",
    response_model=ApiResponse[DeletionRead],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Delete my account",
    description=(
        "Disables the account at once: you are signed out, research stops and no "
        "email is sent. All your data is erased after 30 days. Signing in again "
        "before then restores the account, with the schedule paused."
    ),
    responses=_errors,
)
async def delete_account(
    current_user: CurrentUser, redis: Redis, session: Session, service: Service
) -> ApiResponse[DeletionRead]:
    data = await service.request_deletion(current_user.id, redis, session)
    return ApiResponse(
        message="Account disabled. Sign in before the erase date to restore it.",
        data=data,
    )
