"""
Dependencies for alert routes.

`valid_alert_id` returns 404 both for a missing alert and for another user's.
"""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.models import Alert
from src.alerts.service import AlertService
from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session


def get_alert_service() -> AlertService:
    return AlertService()


async def valid_alert_id(
    alert_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[AlertService, Depends(get_alert_service)],
) -> Alert:
    return await service.get_owned(alert_id, current_user.id, session)
