"""
Data access that spans every domain's tables: everything one user has, and what
has expired. Methods flush or run in the caller's transaction, never commit.
"""

import uuid
from datetime import datetime

from sqlalchemy import String, cast
from sqlalchemy.orm import aliased, selectinload
from sqlmodel import and_, col, delete, exists, func, or_, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.models import Alert
from src.auth.models import User
from src.competitors.models import Competitor
from src.products.models import Product
from src.reports.models import Report
from src.research.enums import JobStatus
from src.research.models import Job, JobCheckpoint, QueryCacheEntry, SourceEmbedding
from src.schedule.enums import ScheduleStatus
from src.schedule.models import Schedule

UNFINISHED = (JobStatus.pending, JobStatus.running)


class AccountRepository:
    """Everything one user has."""

    async def get_user(self, user_id: int, session: AsyncSession) -> User | None:
        return await session.get(User, user_id)

    async def get_user_by_uuid(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> User | None:
        result = await session.exec(select(User).where(User.uuid == public_id))
        return result.first()

    async def lock_user_by_uuid(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> User | None:
        """As `lock_user`, for a request that names the account."""
        result = await session.exec(
            select(User)
            .where(User.uuid == public_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def lock_user(self, user_id: int, session: AsyncSession) -> User | None:
        """Held until the transaction ends: deleting and restoring take turns."""
        result = await session.exec(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def list_products(self, user_id: int, session: AsyncSession) -> list[Product]:
        result = await session.exec(
            select(Product)
            .where(Product.user_id == user_id)
            .order_by(col(Product.created_at), col(Product.id))
        )
        return list(result.all())

    async def list_competitors(
        self, user_id: int, session: AsyncSession
    ) -> list[Competitor]:
        result = await session.exec(
            select(Competitor)
            .where(Competitor.user_id == user_id)
            .options(selectinload(Competitor.competitor_sources))  # type: ignore[arg-type]
            .order_by(col(Competitor.created_at), col(Competitor.id))
        )
        return list(result.all())

    async def get_schedule(
        self, user_id: int, session: AsyncSession
    ) -> Schedule | None:
        result = await session.exec(select(Schedule).where(Schedule.user_id == user_id))
        return result.first()

    async def list_jobs(self, user_id: int, session: AsyncSession) -> list[Job]:
        result = await session.exec(
            select(Job)
            .where(Job.user_id == user_id)
            .order_by(col(Job.created_at), col(Job.id))
        )
        return list(result.all())

    async def list_reports(self, user_id: int, session: AsyncSession) -> list[Report]:
        result = await session.exec(
            select(Report)
            .where(Report.user_id == user_id)
            .options(
                selectinload(Report.competitor),  # type: ignore[arg-type]
                selectinload(Report.feedback),  # type: ignore[arg-type]
            )
            .order_by(col(Report.created_at), col(Report.id))
        )
        return list(result.all())

    async def list_alerts(self, user_id: int, session: AsyncSession) -> list[Alert]:
        result = await session.exec(
            select(Alert)
            .where(Alert.user_id == user_id)
            .options(selectinload(Alert.competitor))  # type: ignore[arg-type]
            .order_by(col(Alert.created_at), col(Alert.id))
        )
        return list(result.all())

    async def stop_work(
        self, user_id: int, now: datetime, session: AsyncSession
    ) -> None:
        """
        Pauses the schedule, cancels unfinished jobs and gives up unsent emails.
        A step that is running finds its checkpoint gone and saves nothing. Rows
        are taken in the order research takes them: schedule, checkpoint, job.
        """
        await session.exec(
            update(Schedule)
            .where(col(Schedule.user_id) == user_id)
            .values(status=ScheduleStatus.paused, next_run_at=None)
        )
        jobs = select(Job.id).where(Job.user_id == user_id)
        await session.exec(
            delete(JobCheckpoint).where(col(JobCheckpoint.job_id).in_(jobs))
        )
        await session.exec(
            update(Job)
            .where(col(Job.user_id) == user_id, col(Job.status).in_(UNFINISHED))
            .values(status=JobStatus.cancelled, completed_at=now)
        )
        for model in (Report, Alert):
            await session.exec(
                update(model)
                .where(col(model.user_id) == user_id)
                .values(email_pending=False)
            )

    async def list_due_for_erasure(
        self, requested_before: datetime, session: AsyncSession
    ) -> list[tuple[int, uuid.UUID]]:
        """(id, uuid) of the accounts whose grace period is over."""
        result = await session.exec(
            select(User.id, User.uuid).where(
                col(User.is_active).is_(False),
                col(User.deletion_requested_at) <= requested_before,
            )
        )
        return list(result.all())

    async def erase(self, user: User, session: AsyncSession) -> None:
        """
        The user and, by the database's cascades, everything they own. Cached
        searches and vectors have no foreign key, so they go first.
        """
        competitors = select(cast(Competitor.uuid, String)).where(
            Competitor.user_id == user.id
        )
        await session.exec(
            delete(QueryCacheEntry).where(col(QueryCacheEntry.scope).in_(competitors))
        )
        jobs = select(Job.uuid).where(Job.user_id == user.id)
        await session.exec(
            delete(SourceEmbedding).where(col(SourceEmbedding.run_id).in_(jobs))
        )
        # Not session.delete: the ORM would load every relationship first.
        await session.exec(delete(User).where(col(User.id) == user.id))


class ExpiryRepository:
    """Deletes what has outlived its retention (R-OPS-6)."""

    async def delete_reports(self, before: datetime, session: AsyncSession) -> int:
        """Each competitor's newest report stays: alert scans compare with it."""
        newer = aliased(Report)
        replaced = exists().where(
            newer.competitor_id == Report.competitor_id,
            or_(
                newer.created_at > Report.created_at,  # type: ignore[operator]
                and_(newer.created_at == Report.created_at, newer.id > Report.id),
            ),
        )
        result = await session.exec(
            delete(Report).where(col(Report.created_at) < before, replaced)
        )
        return result.rowcount

    async def delete_alerts(self, before: datetime, session: AsyncSession) -> int:
        result = await session.exec(delete(Alert).where(col(Alert.created_at) < before))
        return result.rowcount

    async def delete_finished_jobs(
        self, before: datetime, session: AsyncSession
    ) -> int:
        """Their reports and alerts stay, without the link to the job."""
        result = await session.exec(
            delete(Job).where(
                col(Job.status).not_in(UNFINISHED),
                func.coalesce(Job.completed_at, Job.created_at) < before,
            )
        )
        return result.rowcount
