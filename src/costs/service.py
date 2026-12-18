"""
Warns once a month when model cost reaches COST_ALERT_THRESHOLD (R-OPS-5).

It runs with the sweep for unsent emails, so an alert that cannot be sent is
tried again at the next one. The month just ended is checked too, for cost that
crossed the threshold after its last sweep.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.config import settings
from src.costs.pipes import month_of
from src.costs.repository import MonthlyUsageRepository
from src.custom_logging import get_logger
from src.mail import send_budget_alert_email

log = get_logger(__name__)


@dataclass(frozen=True)
class BudgetAlert:
    month: date
    cost_usd: float
    unpriced_calls: int
    search_calls: int
    firecrawl_credits: int


class BudgetAlertService:
    """Runs outside a request, and holds no transaction while the email is sent."""

    def __init__(self, repo: MonthlyUsageRepository | None = None) -> None:
        self.repo = repo or MonthlyUsageRepository()

    async def check(
        self,
        session_factory: Callable[[], AsyncSession],
        now: datetime | None = None,
    ) -> None:
        """Safe to repeat and to run twice at once."""
        now = now or datetime.now(UTC)
        async with session_factory() as session:
            alerts = await self._claim(now, session)
        for alert in alerts:
            await self._send(alert, now, session_factory)

    async def _claim(self, now: datetime, session: AsyncSession) -> list[BudgetAlert]:
        """The alerts to email. Without an address they are only logged."""
        last_month = month_of(month_of(now) - timedelta(days=1))
        rows = await self.repo.lock_unalerted(
            last_month, settings.COST_ALERT_THRESHOLD, now, session
        )
        alerts = []
        for row in rows:
            if not settings.ADMIN_ALERT_EMAIL:
                log.error(
                    "cost.budget.exceeded",
                    month=str(row.month),
                    cost_usd=round(row.cost_usd, 2),
                    threshold_usd=settings.COST_ALERT_THRESHOLD,
                )
                await self.repo.update(row, {"alerted_at": now}, session)
                continue
            alerts.append(
                BudgetAlert(
                    month=row.month,
                    cost_usd=row.cost_usd,
                    unpriced_calls=row.unpriced_calls,
                    search_calls=row.search_calls,
                    firecrawl_credits=row.firecrawl_credits,
                )
            )
            lease = now + timedelta(seconds=settings.JOB_LEASE_SECONDS)
            await self.repo.update(row, {"alert_lease_until": lease}, session)
        await session.commit()
        return alerts

    async def _send(
        self,
        alert: BudgetAlert,
        now: datetime,
        session_factory: Callable[[], AsyncSession],
    ) -> None:
        outcome: dict = {"alert_lease_until": None}
        try:
            async with asyncio.timeout(settings.EMAIL_TIMEOUT_SECONDS):
                await send_budget_alert_email(
                    settings.ADMIN_ALERT_EMAIL,
                    month=alert.month,
                    cost_usd=alert.cost_usd,
                    unpriced_calls=alert.unpriced_calls,
                    search_calls=alert.search_calls,
                    firecrawl_credits=alert.firecrawl_credits,
                    idempotency_key=f"budget-{alert.month:%Y-%m}",
                )
        except Exception as exc:  # whatever it is, the next sweep tries again
            # Only the kind of error: its text can hold the recipient's address.
            log.error(
                "cost.budget.alert_failed",
                month=str(alert.month),
                error=type(exc.__cause__ or exc).__name__,
            )
        else:
            outcome["alerted_at"] = now
            log.warning("cost.budget.alert_sent", month=str(alert.month))
        async with session_factory() as session:
            row = await self.repo.get(alert.month, session)
            if row is not None:
                await self.repo.update(row, outcome, session)
                await session.commit()
