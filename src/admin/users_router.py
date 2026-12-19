"""Admin routes for user accounts and costs (spec 010). Superusers only."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.dependencies import get_admin_user_service, require_superuser
from src.admin.mappers import to_user_summary
from src.admin.models import AdminUser
from src.admin.schemas import (
    AdminUserDetail,
    AdminUserSummary,
    MonthlyCostRead,
    PlanRequest,
    ReasonRequest,
    UserCostFilters,
    UserCostRead,
    UserFilters,
)
from src.admin.users_service import AdminUserService
from src.audit.dependencies import get_client_info
from src.audit.recorder import ClientInfo
from src.auth.dependencies import get_redis
from src.auth.redis import RedisService
from src.db.database import get_session
from src.mail import send_email_by_type
from src.providers.redis_client import RedisClient
from src.research.dependencies import get_redis_cache
from src.schemas import (
    ApiResponse,
    ErrorResponse,
    PageMeta,
    PageParams,
    PaginatedResponse,
    ValidationErrorResponse,
)

router = APIRouter(dependencies=[Depends(require_superuser)])

Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[AdminUserService, Depends(get_admin_user_service)]
CurrentAdmin = Annotated[AdminUser, Depends(require_superuser)]
Client = Annotated[ClientInfo, Depends(get_client_info)]
Redis = Annotated[RedisService, Depends(get_redis)]
Cache = Annotated[RedisClient, Depends(get_redis_cache)]

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"},
    403: {"model": ErrorResponse, "description": "Not an admin, or account disabled"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}
_missing = {
    **_errors,
    404: {"model": ErrorResponse, "description": "No such user"},
}
_change = {
    **_missing,
    409: {"model": ErrorResponse, "description": "The account is not in that state"},
}


@router.get(
    "/users",
    response_model=PaginatedResponse[AdminUserSummary],
    summary="List users",
    description=(
        "Every user, newest first. `search` matches part of an email or full name. "
        "`status` is `active`, `disabled` or `pending_deletion`."
    ),
    responses=_errors,
)
async def list_users(
    filters: Annotated[UserFilters, Query()], session: Session, service: Service
) -> PaginatedResponse[AdminUserSummary]:
    items, total = await service.list_users(
        filters.search, filters.status, filters.limit, filters.offset, session
    )
    return PaginatedResponse(
        message="Users retrieved",
        data=[to_user_summary(item) for item in items],
        meta=PageMeta(total=total, limit=filters.limit, offset=filters.offset),
    )


@router.get(
    "/users/{user_id}",
    response_model=ApiResponse[AdminUserDetail],
    summary="Read a user",
    description="The account, what it holds and what its kept jobs cost.",
    responses=_missing,
)
async def read_user(
    user_id: uuid.UUID, session: Session, service: Service
) -> ApiResponse[AdminUserDetail]:
    return ApiResponse(
        message="User retrieved", data=await service.get_user(user_id, session)
    )


@router.post(
    "/users/{user_id}/disable",
    response_model=ApiResponse[AdminUserSummary],
    summary="Disable a user",
    description=(
        "Ends every session, pauses the schedule, cancels unfinished jobs and "
        "drops unsent emails. Nothing is deleted."
    ),
    responses=_change,
)
async def disable_user(
    user_id: uuid.UUID,
    body: ReasonRequest,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[AdminUserSummary]:
    user = await service.disable(user_id, body.reason, admin.id, client, redis, session)
    return ApiResponse(message="User disabled", data=to_user_summary(user))


@router.post(
    "/users/{user_id}/enable",
    response_model=ApiResponse[AdminUserSummary],
    summary="Enable a user",
    description=(
        "Undoes a disable. The schedule stays paused, and an account waiting to "
        "be deleted stays inactive until its owner signs in."
    ),
    responses=_change,
)
async def enable_user(
    user_id: uuid.UUID,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[AdminUserSummary]:
    user = await service.enable(user_id, admin.id, client, redis, session)
    return ApiResponse(message="User enabled", data=to_user_summary(user))


@router.post(
    "/users/{user_id}/revoke-sessions",
    response_model=ApiResponse[None],
    summary="Sign a user out everywhere",
    description="Ends every session of the user.",
    responses=_missing,
)
async def revoke_user_sessions(
    user_id: uuid.UUID,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[None]:
    await service.revoke_sessions(user_id, admin.id, client, redis, session)
    return ApiResponse(message="Signed out of all devices")


@router.post(
    "/users/{user_id}/password-reset",
    response_model=ApiResponse[None],
    summary="Email a user a password reset code",
    description=(
        "The same code as forgot-password, with the same send limits. The admin "
        "never sees it."
    ),
    responses={
        **_change,
        429: {"model": ErrorResponse, "description": "A code was sent too recently"},
    },
)
async def reset_user_password(
    user_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[None]:
    sent = await service.send_password_reset(user_id, admin.id, client, redis, session)
    send_email_by_type(
        background_tasks, "password_reset", sent.email, sent.name, code=sent.code
    )
    return ApiResponse(message="Reset code sent")


@router.delete(
    "/users/{user_id}",
    response_model=ApiResponse[AdminUserSummary],
    summary="Delete a user's account",
    description=(
        "Starts the same 30-day deletion as the user's own request: signing in "
        "restores it, unless an admin disabled the account."
    ),
    responses=_change,
)
async def delete_user(
    user_id: uuid.UUID,
    body: ReasonRequest,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
    redis: Redis,
) -> ApiResponse[AdminUserSummary]:
    user = await service.request_deletion(
        user_id, body.reason, admin.id, client, redis, session
    )
    return ApiResponse(message="Deletion requested", data=to_user_summary(user))


@router.post(
    "/users/{user_id}/cancel-deletion",
    response_model=ApiResponse[AdminUserSummary],
    summary="Cancel a user's deletion",
    description=(
        "Stops a waiting deletion, whoever asked for it. A disabled account stays "
        "disabled, and the schedule stays paused."
    ),
    responses=_change,
)
async def cancel_user_deletion(
    user_id: uuid.UUID,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
) -> ApiResponse[AdminUserSummary]:
    user = await service.cancel_deletion(user_id, admin.id, client, session)
    return ApiResponse(message="Deletion cancelled", data=to_user_summary(user))


@router.put(
    "/users/{user_id}/plan",
    response_model=ApiResponse[AdminUserSummary],
    summary="Change a user's plan",
    description=(
        "`free` or `paid`. It applies to the next request. Competitors over the "
        "new cap are kept."
    ),
    responses=_change,
)
async def set_user_plan(
    user_id: uuid.UUID,
    body: PlanRequest,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
) -> ApiResponse[AdminUserSummary]:
    user = await service.set_plan(user_id, body.plan, admin.id, client, session)
    return ApiResponse(message="Plan changed", data=to_user_summary(user))


@router.post(
    "/users/{user_id}/reset-runs",
    response_model=ApiResponse[None],
    summary="Reset a user's research runs",
    description="Sets today's count of research runs to zero.",
    responses={
        **_missing,
        500: {"model": ErrorResponse, "description": "The count cannot be reset"},
    },
)
async def reset_user_runs(
    user_id: uuid.UUID,
    admin: CurrentAdmin,
    client: Client,
    session: Session,
    service: Service,
    redis: Cache,
) -> ApiResponse[None]:
    await service.reset_runs(user_id, admin.id, client, redis, session)
    return ApiResponse(message="Research runs reset")


@router.get(
    "/costs",
    response_model=PaginatedResponse[MonthlyCostRead],
    summary="List monthly costs",
    description=(
        "Totals of each calendar month (UTC), newest first. Costs are dollars for "
        "model calls."
    ),
    responses=_errors,
)
async def list_monthly_costs(
    params: Annotated[PageParams, Query()], session: Session, service: Service
) -> PaginatedResponse[MonthlyCostRead]:
    items, total = await service.list_monthly_costs(
        params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Monthly costs retrieved",
        data=[MonthlyCostRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.get(
    "/costs/users",
    response_model=PaginatedResponse[UserCostRead],
    summary="List costs per user",
    description=(
        "Each user's usage for one month (UTC), highest cost first. It counts only "
        "jobs still kept, by when each was created, so it can total less than the "
        "monthly figure."
    ),
    responses=_errors,
)
async def list_user_costs(
    filters: Annotated[UserCostFilters, Query()], session: Session, service: Service
) -> PaginatedResponse[UserCostRead]:
    year, month = filters.month.split("-")
    items, total = await service.list_user_costs(
        date(int(year), int(month), 1), filters.limit, filters.offset, session
    )
    return PaginatedResponse(
        message="Costs per user retrieved, from the jobs still kept",
        data=[UserCostRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=filters.limit, offset=filters.offset),
    )
