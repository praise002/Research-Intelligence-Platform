"""
Dependencies for report routes.

`valid_report_id` is the guard for every route on one report. It returns 404
both for a missing report and for another user's.
"""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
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
