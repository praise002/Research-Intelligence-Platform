import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.dependencies import get_admin_service, require_superuser
from src.admin.mappers import to_review_read, to_review_summary
from src.admin.models import AdminUser
from src.admin.schemas import ReviewReportRead, ReviewReportSummary
from src.admin.service import AdminService
from src.audit.dependencies import get_client_info
from src.audit.recorder import ClientInfo
from src.audit.schemas import (
    AdminAuditEntryRead,
    AdminAuditFilters,
    AuditEntryRead,
    UserAuditFilters,
)
from src.db.database import get_session
from src.research.schemas import JobFilterParams, JobRead
from src.schemas import (
    ApiResponse,
    ErrorResponse,
    PageMeta,
    PageParams,
    PaginatedResponse,
    ValidationErrorResponse,
)

# Every route added here is for superusers only.
router = APIRouter(dependencies=[Depends(require_superuser)])

Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[AdminService, Depends(get_admin_service)]
CurrentAdmin = Annotated[AdminUser, Depends(require_superuser)]

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"},
    403: {"model": ErrorResponse, "description": "Not an admin, or account disabled"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}


@router.get(
    "/logs",
    response_model=PaginatedResponse[JobRead],
    summary="List job logs",
    description=(
        "Research jobs and alert scans of every user, newest first. Filter by "
        "status, job type, competitor and creation time (`date_from` and "
        "`date_to`, inclusive; UTC unless a zone is given, and a date alone "
        "means its first moment). Admins only."
    ),
    responses=_errors,
)
async def list_job_logs(
    filters: Annotated[JobFilterParams, Query()],
    session: Session,
    service: Service,
) -> PaginatedResponse[JobRead]:
    items, total = await service.list_job_logs(filters, session)
    return PaginatedResponse(
        message="Job logs retrieved",
        data=[JobRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=filters.limit, offset=filters.offset),
    )


@router.get(
    "/reports/review",
    response_model=PaginatedResponse[ReviewReportSummary],
    summary="List reports to review",
    description=(
        "Reports of every user that scored below the quality bar or were rated "
        "2 stars or less, newest first, without their text. Admins only."
    ),
    responses=_errors,
)
async def list_review_reports(
    params: Annotated[PageParams, Query()],
    session: Session,
    service: Service,
) -> PaginatedResponse[ReviewReportSummary]:
    items, total = await service.list_review_reports(
        params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Reports to review retrieved",
        data=[to_review_summary(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.get(
    "/reports/review/{report_id}",
    response_model=ApiResponse[ReviewReportRead],
    summary="Read a report to review",
    description=(
        "One listed report with its text. A report that is not on the review list "
        "is not found. Each reading is logged. Admins only."
    ),
    responses={
        **_errors,
        404: {"model": ErrorResponse, "description": "Not on the review list"},
    },
)
async def read_review_report(
    report_id: uuid.UUID,
    admin: CurrentAdmin,
    session: Session,
    service: Service,
    client: Annotated[ClientInfo, Depends(get_client_info)],
) -> ApiResponse[ReviewReportRead]:
    report = await service.read_review_report(report_id, admin.id, session, client)
    return ApiResponse(message="Report retrieved", data=to_review_read(report))


@router.get(
    "/audit-log",
    response_model=PaginatedResponse[AdminAuditEntryRead],
    summary="List admin actions",
    description=(
        "What admins did, newest first. Filter by `actor_id`, `actor_email`, "
        "`action` (repeatable), `target_type`, `target_id`, `from` and `to` "
        "(inclusive; UTC unless a zone is given). Superusers only."
    ),
    responses=_errors,
)
async def list_admin_audit(
    filters: Annotated[AdminAuditFilters, Query()],
    session: Session,
    service: Service,
) -> PaginatedResponse[AdminAuditEntryRead]:
    items, total = await service.list_admin_audit(filters, session)
    return PaginatedResponse(
        message="Admin audit log retrieved",
        data=[AdminAuditEntryRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=filters.limit, offset=filters.offset),
    )


@router.get(
    "/user-audit-log",
    response_model=PaginatedResponse[AuditEntryRead],
    summary="List user actions",
    description=(
        "What users did, newest first, with the same filters as the admin log. "
        "Rows of erased accounts carry no email. Superusers only."
    ),
    responses=_errors,
)
async def list_user_audit(
    filters: Annotated[UserAuditFilters, Query()],
    session: Session,
    service: Service,
) -> PaginatedResponse[AuditEntryRead]:
    items, total = await service.list_user_audit(filters, session)
    return PaginatedResponse(
        message="User audit log retrieved",
        data=[AuditEntryRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=filters.limit, offset=filters.offset),
    )
