"""
Requesting and reading research jobs, and one-off research for a saved
competitor. Jobs are run step by step by runner.py.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.clients import ResearchClients
from src.agent.graph import run_research
from src.agent.state import ResearchState, new_state
from src.agent.steps import FIRST_STEP, state_to_json
from src.competitors.models import Competitor
from src.competitors.pipes import rank_pages
from src.competitors.repository import CompetitorRepository
from src.config import settings
from src.exceptions import NotFound, RateLimitExceeded, ServiceError
from src.jobs.queue import JobQueue
from src.providers.redis_client import RedisClient
from src.providers.usage import Usage, measure_usage
from src.research.enums import JobStatus, JobType, TriggerSource
from src.research.models import Job, JobCheckpoint
from src.research.pipes import publish_step
from src.research.repository import JobCheckpointRepository, JobRepository

DAY_SECONDS = 86_400


@dataclass(frozen=True)
class ResearchRun:
    state: ResearchState
    usage: Usage


class ResearchService:
    def __init__(
        self,
        competitor_repo: CompetitorRepository | None = None,
        job_repo: JobRepository | None = None,
        checkpoint_repo: JobCheckpointRepository | None = None,
    ) -> None:
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.job_repo = job_repo or JobRepository()
        self.checkpoint_repo = checkpoint_repo or JobCheckpointRepository()

    async def trigger(
        self,
        competitor_id: uuid.UUID,
        user_id: uuid.UUID,
        redis: RedisClient,
        queue: JobQueue,
        session: AsyncSession,
    ) -> Job:
        """
        Record an on-demand job and queue its first step. Ownership is checked
        before the daily limit, so a refused request does not use up a run. A job
        that cannot be queued is marked failed.
        """
        competitor = await self.competitor_repo.get_by_id(competitor_id, session)
        if not competitor or competitor.user_id != user_id:
            raise NotFound("Competitor not found")

        # A day starts with the first run and lasts 24 hours (R-JOB-2).
        used = await redis.increment(f"rate_limit:research:{user_id}", ttl=DAY_SECONDS)
        if used > settings.ON_DEMAND_JOBS_PER_DAY:
            raise RateLimitExceeded("You have used all your research runs for today")

        job = await self.job_repo.create(
            Job(
                user_id=user_id,
                competitor_id=competitor_id,
                job_type=JobType.on_demand,
            ),
            session,
        )
        checkpoint = JobCheckpoint(
            job_id=job.id,
            step=FIRST_STEP,
            state=state_to_json(self._initial_state(competitor, job.id)),
        )
        await self.checkpoint_repo.add(checkpoint, session)
        await session.commit()

        try:
            await publish_step(queue, job.id, 0)
        except ServiceError:
            await self.checkpoint_repo.delete(checkpoint, session)
            await self.job_repo.update(
                job,
                {"status": JobStatus.failed, "completed_at": datetime.now(UTC)},
                session,
            )
            await session.commit()
            raise
        await self.checkpoint_repo.mark_published(job.id, 0, session)
        await session.commit()
        return job

    async def list_jobs(
        self, user_id: uuid.UUID, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Job], int]:
        items = await self.job_repo.list_by_user(user_id, limit, offset, session)
        total = await self.job_repo.count_by_user(user_id, session)
        return items, total

    async def get_job(
        self, job_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
    ) -> Job:
        """Another user's job is "not found"."""
        job = await self.job_repo.get_by_id(job_id, session)
        if not job or job.user_id != user_id:
            raise NotFound("Job not found")
        return job

    async def research(
        self,
        competitor_id: uuid.UUID,
        clients: ResearchClients,
        session: AsyncSession,
    ) -> ResearchRun:
        """One full run, with the tokens and cost of its model calls."""
        competitor = await self.competitor_repo.get_by_id(competitor_id, session)
        if not competitor:
            raise NotFound("Competitor not found")
        state = self._initial_state(competitor, uuid.uuid4())
        # A run takes minutes: no transaction stays open while it does.
        await session.commit()
        with measure_usage() as usage:
            result = await run_research(state, clients)
        return ResearchRun(state=result, usage=usage)

    def _initial_state(
        self, competitor: Competitor, job_id: uuid.UUID
    ) -> ResearchState:
        return new_state(
            competitor_id=competitor.id,
            competitor_name=competitor.name,
            competitor_url=competitor.main_url,
            user_id=competitor.user_id,
            job_id=job_id,
            trigger_source=TriggerSource.api,
            saved_pages=rank_pages(
                (source.url for source in competitor.competitor_sources),
                competitor.main_url,
                settings.SAVED_PAGE_LIMIT,
            ),
        )
