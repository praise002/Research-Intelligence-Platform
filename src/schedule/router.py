from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.jobs.dependencies import get_job_queue
from src.jobs.queue import JobQueue
from src.providers.redis_client import RedisClient
from src.research.dependencies import get_redis_cache, get_research_service
from src.research.service import ResearchService
from src.schedule.dependencies import get_schedule_service
from src.schedule.schemas import ScheduleRead, ScheduleRunResponse, ScheduleUpdate
from src.schedule.service import ScheduleService
from src.schemas import ApiResponse, ErrorResponse, ValidationErrorResponse

router = APIRouter()

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[ScheduleService, Depends(get_schedule_service)]
Research = Annotated[ResearchService, Depends(get_research_service)]
Cache = Annotated[RedisClient, Depends(get_redis_cache)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]

_errors = {401: {"model": ErrorResponse, "description": "Not authenticated"}}


@router.get(
    "",
    response_model=ApiResponse[ScheduleRead],
    summary="Get my schedule",
    description=(
        "The signed-in user's research schedule. A user who has never saved one "
        "sees the default, which is paused."
    ),
    responses=_errors,
)
async def get_schedule(
    current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[ScheduleRead]:
    schedule = await service.get_schedule(current_user.id, session)
    return ApiResponse(
        message="Schedule retrieved", data=ScheduleRead.model_validate(schedule)
    )


@router.patch(
    "",
    response_model=ApiResponse[ScheduleRead],
    summary="Change my schedule",
    description=(
        "Changes only the fields included. Set `status` to `active` or `paused`; "
        "pausing cancels scheduled jobs that are still waiting their turn. "
        "`scheduled_time` (HH:MM) is local to `timezone`. Only a weekly schedule "
        "has a `day_of_week`."
    ),
    responses={
        **_errors,
        422: {
            "model": ValidationErrorResponse | ErrorResponse,
            "description": "Invalid value, or a weekday on a daily schedule",
        },
    },
)
async def update_schedule(
    body: ScheduleUpdate, current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[ScheduleRead]:
    schedule = await service.update_schedule(current_user.id, body, session)
    return ApiResponse(
        message="Schedule updated", data=ScheduleRead.model_validate(schedule)
    )


@router.post(
    "/run-now",
    response_model=ApiResponse[ScheduleRunResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Research every competitor now",
    description=(
        "Queues one job for each of your competitors, whatever your schedule says. "
        "Each job uses one of your daily runs; with too few left, nothing starts."
    ),
    responses={
        **_errors,
        429: {"model": ErrorResponse, "description": "Not enough runs left today"},
        500: {"model": ErrorResponse, "description": "Queue or limit check down"},
    },
)
async def run_now(
    current_user: CurrentUser,
    redis: Cache,
    queue: Queue,
    session: Session,
    research: Research,
) -> ApiResponse[ScheduleRunResponse]:
    jobs, total = await research.run_all(current_user.id, redis, queue, session)
    message = (
        f"Research started for {len(jobs)} of {total} competitors"
        if total
        else "You have no competitors to research"
    )
    return ApiResponse(
        message=message,
        data=ScheduleRunResponse(job_ids=[job.uuid for job in jobs]),
    )
