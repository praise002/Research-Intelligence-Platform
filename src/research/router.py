import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.jobs.dependencies import get_job_queue
from src.jobs.queue import JobQueue
from src.providers.redis_client import RedisClient
from src.research.dependencies import get_redis_cache, get_research_service
from src.research.schemas import (
    JobStatusRead,
    ResearchTriggerCreate,
    ResearchTriggerResponse,
)
from src.research.service import ResearchService
from src.schemas import (
    ApiResponse,
    ErrorResponse,
    PageMeta,
    PageParams,
    PaginatedResponse,
    ValidationErrorResponse,
)

router = APIRouter()

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[ResearchService, Depends(get_research_service)]
Cache = Annotated[RedisClient, Depends(get_redis_cache)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]

_auth_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"}
}
_invalid = {422: {"model": ValidationErrorResponse, "description": "Validation error"}}


@router.post(
    "/trigger",
    response_model=ApiResponse[ResearchTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request research",
    description=(
        "Queues research for one of your competitors and returns at once. The job "
        "runs in the background: read its status to follow it. Runs are limited "
        "per day."
    ),
    responses={
        **_auth_errors,
        **_invalid,
        404: {"model": ErrorResponse, "description": "Competitor not found"},
        429: {"model": ErrorResponse, "description": "Daily limit reached"},
        500: {"model": ErrorResponse, "description": "Queue or limit check down"},
    },
)
async def trigger_research(
    body: ResearchTriggerCreate,
    current_user: CurrentUser,
    redis: Cache,
    queue: Queue,
    session: Session,
    service: Service,
) -> ApiResponse[ResearchTriggerResponse]:
    job = await service.trigger(
        body.competitor_id, current_user.id, redis, queue, session
    )
    return ApiResponse(
        message="Research requested",
        data=ResearchTriggerResponse(job_id=job.uuid, status=job.status),
    )


@router.get(
    "/jobs",
    response_model=PaginatedResponse[JobStatusRead],
    summary="List research jobs",
    description="Research jobs of the signed-in user, newest first.",
    responses={**_auth_errors, **_invalid},
)
async def list_jobs(
    params: Annotated[PageParams, Query()],
    current_user: CurrentUser,
    session: Session,
    service: Service,
) -> PaginatedResponse[JobStatusRead]:
    items, total = await service.list_jobs(
        current_user.id, params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Jobs retrieved",
        data=[JobStatusRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.get(
    "/jobs/{job_id}",
    response_model=ApiResponse[JobStatusRead],
    summary="Get a research job",
    description="The status of one research job.",
    responses={
        **_auth_errors,
        **_invalid,
        404: {"model": ErrorResponse, "description": "Job not found"},
    },
)
async def get_job(
    job_id: uuid.UUID, current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[JobStatusRead]:
    job = await service.get_job(job_id, current_user.id, session)
    return ApiResponse(message="Job retrieved", data=JobStatusRead.model_validate(job))
