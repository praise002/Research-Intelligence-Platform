"""Data access for research jobs and the pipeline's vector tables."""

import uuid
from datetime import datetime

from sqlalchemy.orm import aliased, selectinload
from sqlmodel import col, delete, exists, func, or_, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.competitors.models import Competitor
from src.costs.pipes import usage_columns
from src.providers.usage import Usage
from src.reports.models import Report
from src.repositories.base_repository import BaseRepository
from src.research.enums import JobStatus, JobType
from src.research.models import Job, JobCheckpoint, QueryCacheEntry, SourceEmbedding
from src.research.schemas import JobFilterParams
from src.schedule.enums import ScheduleStatus
from src.schedule.models import Schedule

RELEASE_LOCK_KEY = 6002  # any number no other advisory lock uses


def _matching(filters: JobFilterParams) -> list:
    conditions: list = []
    if filters.status:
        conditions.append(col(Job.status) == filters.status)
    if filters.job_type:
        conditions.append(col(Job.job_type) == filters.job_type)
    if filters.competitor_id:
        wanted = select(Competitor.id).where(Competitor.uuid == filters.competitor_id)
        conditions.append(col(Job.competitor_id) == wanted.scalar_subquery())
    if filters.date_from:
        conditions.append(col(Job.created_at) >= filters.date_from)
    if filters.date_to:
        conditions.append(col(Job.created_at) <= filters.date_to)
    return conditions


class JobRepository(BaseRepository[Job]):
    """Research jobs, listed per owning user except in the admin logs."""

    def __init__(self) -> None:
        super().__init__(Job)

    async def list_by_user(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> list[Job]:
        result = await session.exec(
            select(Job)
            .where(Job.user_id == user_id)
            .order_by(col(Job.created_at).desc(), col(Job.id))
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_by_user(self, user_id: int, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count()).select_from(Job).where(Job.user_id == user_id)
        )
        return result.one()

    async def list_all(
        self, filters: JobFilterParams, session: AsyncSession
    ) -> list[Job]:
        """Every user's jobs, for admins, with their competitors loaded."""
        result = await session.exec(
            select(Job)
            .options(selectinload(Job.competitor))  # type: ignore[arg-type]
            .where(*_matching(filters))
            .order_by(col(Job.created_at).desc(), col(Job.id))
            .limit(filters.limit)
            .offset(filters.offset)
        )
        return list(result.all())

    async def count_all(self, filters: JobFilterParams, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count()).select_from(Job).where(*_matching(filters))
        )
        return result.one()

    async def pk_of(self, public_id: uuid.UUID, session: AsyncSession) -> int | None:
        result = await session.exec(select(Job.id).where(Job.uuid == public_id))
        return result.first()

    async def add_usage(self, job_id: int, usage: Usage, session: AsyncSession) -> None:
        """Adds to the job's totals. A deleted job is left alone."""
        await session.exec(
            update(Job)
            .where(col(Job.id) == job_id)
            .values(
                {
                    name: getattr(Job, name) + value
                    for name, value in usage_columns(usage).items()
                }
            )
        )

    async def list_due_for_scan(
        self, since: datetime, limit: int, session: AsyncSession
    ) -> list[tuple[int, uuid.UUID]]:
        """
        (id, uuid) of competitors to scan for changes (D40): their owner is enabled and has an
        active schedule, they have a report, and no scan was started after
        `since` and left to run. Their schedules are held until the transaction
        ends, and one being changed is passed over, so that a pause cannot miss a
        scan created alongside it.
        """
        # After a change of website, only a report of research asked for after
        # the change counts: the earlier ones describe the old site (R-DIS-10).
        asked_after_change = aliased(Job)
        has_report = exists().where(
            col(Report.competitor_id) == col(Competitor.id),
            or_(
                col(Competitor.website_changed_at).is_(None),
                exists().where(
                    col(asked_after_change.id) == col(Report.job_id),
                    col(asked_after_change.created_at)
                    > col(Competitor.website_changed_at),
                ),
            ),
        )
        scanned = exists().where(
            col(Job.competitor_id) == col(Competitor.id),
            col(Job.job_type) == JobType.alert_scan,
            col(Job.created_at) > since,
            col(Job.status) != JobStatus.cancelled,
        )
        result = await session.exec(
            select(Competitor.id, Competitor.uuid)
            .join(User, col(User.id) == col(Competitor.user_id))
            .join(Schedule, col(Schedule.user_id) == col(Competitor.user_id))
            .where(
                col(User.is_active).is_(True),
                Schedule.status == ScheduleStatus.active,
                col(Schedule.alerts_enabled).is_(True),
                has_report,
                ~scanned,
            )
            .order_by(col(Competitor.created_at), col(Competitor.id))
            .limit(limit)
            .with_for_update(read=True, skip_locked=True, of=Schedule)
        )
        return list(result.all())


class JobCheckpointRepository:
    async def add(self, checkpoint: JobCheckpoint, session: AsyncSession) -> None:
        session.add(checkpoint)
        await session.flush()

    async def lock(self, job_id: int, session: AsyncSession) -> JobCheckpoint | None:
        """Held until the transaction ends, so two deliveries take turns."""
        result = await session.exec(
            select(JobCheckpoint)
            .where(JobCheckpoint.job_id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def lock_release_times(self, session: AsyncSession) -> None:
        """Until the transaction ends, only the caller assigns release times."""
        await session.exec(select(func.pg_advisory_xact_lock(RELEASE_LOCK_KEY)))

    async def count_by_release_time(
        self, since: datetime, session: AsyncSession
    ) -> dict[datetime, int]:
        result = await session.exec(
            select(JobCheckpoint.release_at, func.count())
            .where(col(JobCheckpoint.release_at) >= since)
            .group_by(col(JobCheckpoint.release_at))
        )
        return dict(result.all())

    async def list_releasable(
        self, now: datetime, limit: int, session: AsyncSession
    ) -> list[tuple[int, uuid.UUID]]:
        """(id, uuid) of scheduled jobs whose time has come and whose first message is unsent."""
        result = await session.exec(
            select(JobCheckpoint.job_id, Job.uuid)
            .join(Job, col(Job.id) == col(JobCheckpoint.job_id))
            .where(
                col(JobCheckpoint.published).is_(False),
                JobCheckpoint.sequence == 0,
                col(JobCheckpoint.release_at) <= now,
            )
            .order_by(col(JobCheckpoint.release_at), col(JobCheckpoint.job_id))
            .limit(limit)
        )
        return list(result.all())

    async def lock_waiting(
        self, user_id: int, session: AsyncSession
    ) -> list[JobCheckpoint]:
        """
        A user's timer-started jobs whose first message is unsent, locked until
        the transaction ends.
        """
        result = await session.exec(
            select(JobCheckpoint)
            .join(Job, col(Job.id) == col(JobCheckpoint.job_id))
            .where(
                Job.user_id == user_id,
                col(JobCheckpoint.published).is_(False),
                JobCheckpoint.sequence == 0,
                col(JobCheckpoint.release_at).is_not(None),
            )
            .with_for_update(of=JobCheckpoint)
        )
        return list(result.all())

    async def lock_waiting_scans(
        self, user_id: int, session: AsyncSession
    ) -> list[JobCheckpoint]:
        """
        The waiting jobs of `lock_waiting` that are alert scans, locked until the
        transaction ends.
        """
        result = await session.exec(
            select(JobCheckpoint)
            .join(Job, col(Job.id) == col(JobCheckpoint.job_id))
            .where(
                Job.user_id == user_id,
                Job.job_type == JobType.alert_scan,
                col(JobCheckpoint.published).is_(False),
                JobCheckpoint.sequence == 0,
                col(JobCheckpoint.release_at).is_not(None),
            )
            .with_for_update(of=JobCheckpoint)
        )
        return list(result.all())

    async def mark_published(
        self, job_id: int, sequence: int, session: AsyncSession
    ) -> None:
        await session.exec(
            update(JobCheckpoint)
            .where(
                col(JobCheckpoint.job_id) == job_id,
                col(JobCheckpoint.sequence) == sequence,
            )
            .values(published=True)
        )

    async def delete(self, checkpoint: JobCheckpoint, session: AsyncSession) -> None:
        await session.delete(checkpoint)
        await session.flush()


class SourceEmbeddingRepository:
    async def nearest_similarity(
        self,
        run_id: uuid.UUID,
        url: str,
        embedding: list[float],
        session: AsyncSession,
    ) -> float | None:
        """Cosine similarity to the closest other source of the run."""
        distance = col(SourceEmbedding.embedding).cosine_distance(embedding)
        statement = (
            select(distance)
            .where(SourceEmbedding.run_id == run_id, SourceEmbedding.url != url)
            .order_by(distance)
            .limit(1)
        )
        found = (await session.exec(statement)).first()
        return None if found is None else 1 - found

    async def add(self, entry: SourceEmbedding, session: AsyncSession) -> None:
        session.add(entry)
        await session.flush()

    async def delete_older_than(self, cutoff: datetime, session: AsyncSession) -> None:
        await session.exec(
            delete(SourceEmbedding).where(col(SourceEmbedding.created_at) < cutoff)
        )


class QueryCacheRepository:
    async def most_similar(
        self,
        scope: str,
        params: str,
        embedding: list[float],
        newer_than: datetime,
        session: AsyncSession,
    ) -> tuple[QueryCacheEntry, float] | None:
        """The closest unexpired entry and its cosine similarity."""
        distance = col(QueryCacheEntry.embedding).cosine_distance(embedding)
        statement = (
            select(QueryCacheEntry, distance)
            .where(
                QueryCacheEntry.scope == scope,
                QueryCacheEntry.params == params,
                col(QueryCacheEntry.created_at) >= newer_than,
            )
            .order_by(distance)
            .limit(1)
        )
        found = (await session.exec(statement)).first()
        return None if found is None else (found[0], 1 - found[1])

    async def add(self, entry: QueryCacheEntry, session: AsyncSession) -> None:
        session.add(entry)
        await session.flush()

    async def delete_older_than(self, cutoff: datetime, session: AsyncSession) -> None:
        await session.exec(
            delete(QueryCacheEntry).where(col(QueryCacheEntry.created_at) < cutoff)
        )
