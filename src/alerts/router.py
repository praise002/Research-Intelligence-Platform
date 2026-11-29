from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.dependencies import get_alert_service, valid_alert_id
from src.alerts.models import Alert
from src.alerts.schemas import AlertRead, AlertSummary
from src.alerts.service import AlertService
from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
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
Service = Annotated[AlertService, Depends(get_alert_service)]
Owned = Annotated[Alert, Depends(valid_alert_id)]

_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}


@router.get(
    "",
    response_model=PaginatedResponse[AlertSummary],
    summary="List alerts",
    description=(
        "Alerts of the signed-in user, newest first, with long content shortened."
    ),
    responses=_errors,
)
async def list_alerts(
    params: Annotated[PageParams, Query()],
    current_user: CurrentUser,
    session: Session,
    service: Service,
) -> PaginatedResponse[AlertSummary]:
    items, total = await service.list_alerts(
        current_user.id, params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Alerts retrieved",
        data=[AlertSummary.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.get(
    "/{alert_id}",
    response_model=ApiResponse[AlertRead],
    summary="Read an alert",
    description="One alert in full, with the address of its source.",
    responses={**_errors, 404: {"model": ErrorResponse, "description": "Not found"}},
)
async def get_alert(alert: Owned) -> ApiResponse[AlertRead]:
    return ApiResponse(message="Alert retrieved", data=AlertRead.model_validate(alert))
