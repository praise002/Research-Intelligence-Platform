from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.competitors.dependencies import get_competitor_service, valid_competitor_id
from src.competitors.models import Competitor
from src.competitors.schemas import (
    CompetitorCreate,
    CompetitorRead,
    CompetitorSummary,
    CompetitorUpdate,
)
from src.competitors.service import CompetitorService
from src.config import settings
from src.db.database import get_session
from src.jobs.dependencies import get_job_queue
from src.jobs.queue import JobQueue
from src.rate_limit import rate_limit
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
Service = Annotated[CompetitorService, Depends(get_competitor_service)]
Owned = Annotated[Competitor, Depends(valid_competitor_id)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]

_auth_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"}
}
_one_errors = {
    **_auth_errors,
    404: {"model": ErrorResponse, "description": "Competitor not found"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}
_conflict = {409: {"model": ErrorResponse, "description": "Name already used"}}


@router.get(
    "",
    response_model=PaginatedResponse[CompetitorSummary],
    summary="List competitors",
    description="Competitors of the signed-in user, oldest first.",
    responses=_auth_errors,
)
async def list_competitors(
    params: Annotated[PageParams, Query()],
    current_user: CurrentUser,
    session: Session,
    service: Service,
) -> PaginatedResponse[CompetitorSummary]:
    items, total = await service.list_competitors(
        current_user.id, params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Competitors retrieved",
        data=[CompetitorSummary.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.post(
    "",
    response_model=ApiResponse[CompetitorRead],
    status_code=status.HTTP_201_CREATED,
    summary="Add a competitor",
    description=(
        "Saves the competitor under one of your products and returns at once. "
        "Its key pages are found in the background: read `discovery_status` to "
        "follow that. The address must be a public website. The same company can "
        "be added under two products, once under each."
    ),
    responses={
        **_auth_errors,
        **_conflict,
        422: {
            "model": ValidationErrorResponse,
            "description": "Validation error or unsafe URL",
        },
    },
)
async def add_competitor(
    body: CompetitorCreate,
    current_user: CurrentUser,
    queue: Queue,
    session: Session,
    service: Service,
) -> ApiResponse[CompetitorRead]:
    competitor = await service.add_competitor(
        current_user.id, body.product_id, body.name, body.main_url, queue, session
    )
    return ApiResponse(
        message="Competitor added", data=CompetitorRead.model_validate(competitor)
    )


@router.get(
    "/{competitor_id}",
    response_model=ApiResponse[CompetitorRead],
    summary="Get a competitor",
    description="One competitor with its discovered pages.",
    responses=_one_errors,
)
async def get_competitor(competitor: Owned) -> ApiResponse[CompetitorRead]:
    return ApiResponse(
        message="Competitor retrieved", data=CompetitorRead.model_validate(competitor)
    )


@router.post(
    "/{competitor_id}/discover",
    response_model=ApiResponse[CompetitorRead],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Find a competitor's pages again",
    description=(
        "Queues a new search for the competitor's key pages and returns at "
        "once with `discovery_status` `pending`. The saved pages stay until a "
        "search succeeds, and are then replaced. Refused while a search is "
        "running."
    ),
    dependencies=[
        Depends(rate_limit("rediscover", settings.DISCOVERY_REQUESTS_PER_MINUTE))
    ],
    responses={
        **_one_errors,
        409: {"model": ErrorResponse, "description": "A search is already running"},
        429: {"model": ErrorResponse, "description": "Too many requests"},
    },
)
async def rediscover_competitor(
    competitor: Owned, queue: Queue, session: Session, service: Service
) -> ApiResponse[CompetitorRead]:
    updated = await service.request_rediscovery(competitor, queue, session)
    return ApiResponse(
        message="Page search queued", data=CompetitorRead.model_validate(updated)
    )


@router.patch(
    "/{competitor_id}",
    response_model=ApiResponse[CompetitorRead],
    summary="Update a competitor",
    description=(
        "Changes only the fields sent. A new address on another website drops "
        "the saved pages and queues a search for the new site's pages."
    ),
    responses={**_one_errors, **_conflict},
)
async def update_competitor(
    competitor: Owned,
    body: CompetitorUpdate,
    queue: Queue,
    session: Session,
    service: Service,
) -> ApiResponse[CompetitorRead]:
    updated = await service.update_competitor(
        competitor, body.model_dump(exclude_unset=True), queue, session
    )
    return ApiResponse(
        message="Competitor updated", data=CompetitorRead.model_validate(updated)
    )


@router.delete(
    "/{competitor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a competitor",
    description="Removes the competitor and everything that depends on it.",
    responses=_one_errors,
)
async def delete_competitor(
    competitor: Owned, session: Session, service: Service
) -> None:
    await service.delete_competitor(competitor, session)
