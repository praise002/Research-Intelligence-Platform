from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.jobs.dependencies import get_job_queue
from src.jobs.queue import JobQueue
from src.reports.dependencies import (
    get_report_service,
    limit_resends,
    valid_report_id,
)
from src.reports.models import Report
from src.reports.schemas import (
    FeedbackCreate,
    FeedbackRead,
    ReportListParams,
    ReportRead,
    ReportSummary,
    ResendRead,
)
from src.reports.service import ReportService
from src.schemas import (
    ApiResponse,
    ErrorResponse,
    PageMeta,
    PaginatedResponse,
    ValidationErrorResponse,
)

router = APIRouter()

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[ReportService, Depends(get_report_service)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]
Owned = Annotated[Report, Depends(valid_report_id)]

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}


@router.get(
    "",
    response_model=PaginatedResponse[ReportSummary],
    summary="List or search reports",
    description=(
        "Reports of the signed-in user, newest first, without their text. With "
        "`q`, only those whose text matches."
    ),
    responses=_errors,
)
async def list_reports(
    params: Annotated[ReportListParams, Query()],
    current_user: CurrentUser,
    session: Session,
    service: Service,
) -> PaginatedResponse[ReportSummary]:
    items, total = await service.list_reports(
        current_user.id, params.q, params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Reports retrieved",
        data=[ReportSummary.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.get(
    "/{report_id}",
    response_model=ApiResponse[ReportRead],
    summary="Read a report",
    description="One report as Markdown, with any rating given to it.",
    responses={**_errors, 404: {"model": ErrorResponse, "description": "Not found"}},
)
async def get_report(report: Owned) -> ApiResponse[ReportRead]:
    return ApiResponse(
        message="Report retrieved", data=ReportRead.model_validate(report)
    )


@router.post(
    "/{report_id}/feedback",
    response_model=ApiResponse[FeedbackRead],
    status_code=status.HTTP_201_CREATED,
    summary="Rate a report",
    description="One rating of 1 to 5 stars per report, with an optional comment.",
    responses={
        **_errors,
        404: {"model": ErrorResponse, "description": "Report not found"},
        409: {"model": ErrorResponse, "description": "Already rated"},
    },
)
async def add_feedback(
    report: Owned, body: FeedbackCreate, session: Session, service: Service
) -> ApiResponse[FeedbackRead]:
    feedback = await service.add_feedback(report, body.rating, body.comment, session)
    return ApiResponse(
        message="Feedback saved", data=FeedbackRead.model_validate(feedback)
    )


@router.get(
    "/{report_id}/feedback",
    response_model=ApiResponse[FeedbackRead],
    summary="Read a report's rating",
    description="The rating given to one report, if there is one.",
    responses={
        **_errors,
        404: {"model": ErrorResponse, "description": "Report or rating not found"},
    },
)
async def get_feedback(report: Owned, service: Service) -> ApiResponse[FeedbackRead]:
    return ApiResponse(
        message="Feedback retrieved",
        data=FeedbackRead.model_validate(service.get_feedback(report)),
    )


@router.post(
    "/{report_id}/resend",
    response_model=ApiResponse[ResendRead],
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_resends)],
    summary="Email a report again",
    description=(
        "Queues the email of a report whose `delivery_status` is `not_sent` and "
        "returns at once with `pending`. Refused for a report that was sent or "
        "is being sent."
    ),
    responses={
        **_errors,
        404: {"model": ErrorResponse, "description": "Report not found"},
        409: {"model": ErrorResponse, "description": "Sent, or being sent"},
        429: {"model": ErrorResponse, "description": "Too many resends"},
    },
)
async def resend_report(
    report: Owned, queue: Queue, session: Session, service: Service
) -> ApiResponse[ResendRead]:
    resent = await service.request_resend(report, queue, session)
    return ApiResponse(
        message="Report queued for email", data=ResendRead.model_validate(resent)
    )
