"""Data access for monthly cost totals."""

from datetime import date, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.costs.models import MonthlyUsage
from src.costs.pipes import usage_columns
from src.providers.usage import Usage


class MonthlyUsageRepository:
    async def add(self, month: date, usage: Usage, session: AsyncSession) -> None:
        """Adds to the month's totals, in one statement so none is lost."""
        values = usage_columns(usage)
        statement = insert(MonthlyUsage).values(month=month, **values)
        table = MonthlyUsage.__table__  # type: ignore[attr-defined]
        await session.exec(
            statement.on_conflict_do_update(
                index_elements=[table.c.month],
                set_={
                    name: table.c[name] + statement.excluded[name] for name in values
                },
            )
        )

    async def lock_unalerted(
        self,
        since: date,
        threshold: float,
        now: datetime,
        session: AsyncSession,
    ) -> list[MonthlyUsage]:
        """
        Months from `since` on that reached the threshold and still need their
        alert, which nothing else is sending. Locked until the transaction ends.
        """
        result = await session.exec(
            select(MonthlyUsage)
            .where(
                col(MonthlyUsage.month) >= since,
                col(MonthlyUsage.cost_usd) >= threshold,
                col(MonthlyUsage.alerted_at).is_(None),
                or_(
                    col(MonthlyUsage.alert_lease_until).is_(None),
                    col(MonthlyUsage.alert_lease_until) < now,
                ),
            )
            .order_by(col(MonthlyUsage.month))
            .with_for_update(skip_locked=True)
        )
        return list(result.all())

    async def get(self, month: date, session: AsyncSession) -> MonthlyUsage | None:
        return await session.get(MonthlyUsage, month)

    async def update(
        self, row: MonthlyUsage, updates: dict, session: AsyncSession
    ) -> None:
        for field, value in updates.items():
            setattr(row, field, value)
        session.add(row)
        await session.flush()
