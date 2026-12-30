"""
Dependencies for report routes.

`valid_report_id` is the guard for every route on one report. It returns 404
both for a missing report and for another user's.
"""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.config import settings
from src.db.database import get_session
from src.exceptions import RateLimitExceeded
from src.reports.models import Report
from src.reports.service import ReportService


def get_report_service() -> ReportService:
    return ReportService()


async def valid_report_id(
    report_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[ReportService, Depends(get_report_service)],
) -> Report:
    return await service.get_owned(report_id, current_user.id, session)


RESEND_WINDOW_SECONDS = 3600


async def limit_resends(
    request: Request, current_user: Annotated[User, Depends(get_current_user)]
) -> None:
    """RESEND_REQUESTS_PER_HOUR asks per user, counted in Redis (R-RSD-9)."""
    key = f"rate_limit:resend:{current_user.uuid}"
    async with request.app.state.redis_client.pipeline(transaction=True) as pipe:
        pipe.set(key, 0, ex=RESEND_WINDOW_SECONDS, nx=True)
        pipe.incr(key)
        _, count = await pipe.execute()
    if count > settings.RESEND_REQUESTS_PER_HOUR:
        raise RateLimitExceeded()
