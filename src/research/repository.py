"""Data access for research jobs and the pipeline's vector tables."""

import uuid
from datetime import datetime

from sqlmodel import col, delete, func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from src.repositories.base_repository import BaseRepository
from src.research.models import Job, JobCheckpoint, QueryCacheEntry, SourceEmbedding


class JobRepository(BaseRepository[Job]):
    """Research jobs, always listed per owning user."""

    def __init__(self) -> None:
        super().__init__(Job)

    async def list_by_user(
        self, user_id: uuid.UUID, limit: int, offset: int, session: AsyncSession
    ) -> list[Job]:
        result = await session.exec(
            select(Job)
            .where(Job.user_id == user_id)
            .order_by(col(Job.created_at).desc(), col(Job.id))
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_by_user(self, user_id: uuid.UUID, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count()).select_from(Job).where(Job.user_id == user_id)
        )
        return result.one()


class JobCheckpointRepository:
    async def add(self, checkpoint: JobCheckpoint, session: AsyncSession) -> None:
        session.add(checkpoint)
        await session.flush()

    async def lock(
        self, job_id: uuid.UUID, session: AsyncSession
    ) -> JobCheckpoint | None:
        """Held until the transaction ends, so two deliveries take turns."""
        result = await session.exec(
            select(JobCheckpoint)
            .where(JobCheckpoint.job_id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def mark_published(
        self, job_id: uuid.UUID, sequence: int, session: AsyncSession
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
