"""Data access for the admin's view of users and costs. Reads only."""

from datetime import datetime

from sqlalchemy import func
from sqlmodel import and_, col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.enums import UserStatus
from src.auth.models import User
from src.competitors.models import Competitor
from src.costs.models import MonthlyUsage
from src.reports.models import Report
from src.research.models import Job

_WAITING = col(User.deletion_requested_at).is_not(None)
# Inactive with no deletion waiting was disabled by hand, before disabled_at.
_DISABLED = or_(
    col(User.disabled_at).is_not(None),
    and_(col(User.is_active).is_(False), col(User.deletion_requested_at).is_(None)),
)
STATUS_FILTERS = {
    UserStatus.disabled: _DISABLED,
    UserStatus.pending_deletion: and_(_WAITING, col(User.disabled_at).is_(None)),
    UserStatus.active: and_(~_DISABLED, ~_WAITING),
}
USAGE = (
    "model_calls",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "unpriced_calls",
    "search_calls",
    "firecrawl_credits",
)


def _matching(search: str | None, status: UserStatus | None) -> list:
    conditions = []
    if search:
        full_name = col(User.first_name) + " " + col(User.last_name)
        conditions.append(
            or_(
                col(User.email).icontains(search, autoescape=True),
                full_name.icontains(search, autoescape=True),
            )
        )
    if status:
        conditions.append(STATUS_FILTERS[status])
    return conditions


def _month_jobs(start: datetime, end: datetime) -> list:
    """Jobs of the period that called a paid service."""
    return [
        col(Job.created_at) >= start,
        col(Job.created_at) < end,
        or_(
            col(Job.model_calls) > 0,
            col(Job.search_calls) > 0,
            col(Job.firecrawl_credits) > 0,
        ),
    ]


class AdminUserRepository:
    async def list_users(
        self,
        search: str | None,
        status: UserStatus | None,
        limit: int,
        offset: int,
        session: AsyncSession,
    ) -> list[User]:
        result = await session.exec(
            select(User)
            .where(*_matching(search, status))
            .order_by(col(User.created_at).desc(), col(User.id))
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_users(
        self, search: str | None, status: UserStatus | None, session: AsyncSession
    ) -> int:
        result = await session.exec(
            select(func.count()).select_from(User).where(*_matching(search, status))
        )
        return result.one()

    async def count_owned(
        self,
        model: type[Competitor] | type[Job] | type[Report],
        user_id: int,
        session: AsyncSession,
    ) -> int:
        result = await session.exec(
            select(func.count()).select_from(model).where(model.user_id == user_id)
        )
        return result.one()

    async def job_cost(self, user_id: int, session: AsyncSession) -> float:
        result = await session.exec(
            select(func.coalesce(func.sum(col(Job.cost_usd)), 0.0)).where(
                Job.user_id == user_id
            )
        )
        return result.one()

    async def list_months(
        self, limit: int, offset: int, session: AsyncSession
    ) -> list[MonthlyUsage]:
        result = await session.exec(
            select(MonthlyUsage)
            .order_by(col(MonthlyUsage.month).desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_months(self, session: AsyncSession) -> int:
        result = await session.exec(select(func.count()).select_from(MonthlyUsage))
        return result.one()

    async def list_user_costs(
        self,
        start: datetime,
        end: datetime,
        limit: int,
        offset: int,
        session: AsyncSession,
    ) -> list[dict]:
        totals = [func.sum(getattr(Job, name)).label(name) for name in USAGE]
        result = await session.exec(
            select(col(User.uuid).label("user_id"), col(User.email), *totals)  # type: ignore[call-overload]
            .join(User, col(User.id) == col(Job.user_id))
            .where(*_month_jobs(start, end))
            .group_by(col(Job.user_id), col(User.uuid), col(User.email))
            .order_by(func.sum(col(Job.cost_usd)).desc(), col(Job.user_id))
            .limit(limit)
            .offset(offset)
        )
        return [dict(row._mapping) for row in result.all()]

    async def count_user_costs(
        self, start: datetime, end: datetime, session: AsyncSession
    ) -> int:
        result = await session.exec(
            select(func.count(func.distinct(col(Job.user_id)))).where(
                *_month_jobs(start, end)
            )
        )
        return result.one()
