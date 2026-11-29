"""Business logic for reading alerts. Alert scans write them."""

import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.models import Alert
from src.alerts.repository import AlertRepository
from src.exceptions import NotFound


class AlertService:
    def __init__(self, repo: AlertRepository | None = None) -> None:
        self.repo = repo or AlertRepository()

    async def list_alerts(
        self, user_id: uuid.UUID, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Alert], int]:
        items = await self.repo.list_by_user(user_id, limit, offset, session)
        total = await self.repo.count_by_user(user_id, session)
        return items, total

    async def get_owned(
        self, alert_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
    ) -> Alert:
        """Another user's alert is "not found", so IDs cannot be probed."""
        alert = await self.repo.get_by_id(alert_id, session)
        if not alert or alert.user_id != user_id:
            raise NotFound("Alert not found")
        return alert
