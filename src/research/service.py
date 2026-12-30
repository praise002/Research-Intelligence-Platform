"""
Requesting and reading research jobs, and one-off research for a saved
competitor. Jobs are run step by step by runner.py.
"""

import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.clients import ResearchClients
from src.agent.graph import run_research
from src.agent.state import ResearchState
from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.auth.models import User
from src.auth.repository import AuthRepository
from src.competitors.exceptions import CompetitorNotReady
from src.competitors.models import Competitor
from src.competitors.pipes import is_searching
from src.competitors.repository import CompetitorRepository
from src.exceptions import NotFound, RateLimitExceeded, ServiceError
from src.jobs.queue import JobQueue
from src.plans.pipes import limits_for
from src.providers.redis_client import RedisClient
from src.providers.usage import Usage, measure_usage
from src.research.creation import add_job
from src.research.enums import JobStatus, TriggerSource
from src.research.models import Job, JobCheckpoint
from src.research.pipes import daily_limit_key, initial_state, publish_step
from src.research.repository import JobCheckpointRepository, JobRepository

# A day starts with the first run and lasts 24 hours (R-JOB-2).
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
        user_repo: AuthRepository | None = None,
    ) -> None:
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.job_repo = job_repo or JobRepository()
        self.checkpoint_repo = checkpoint_repo or JobCheckpointRepository()
        self.user_repo = user_repo or AuthRepository()

    async def trigger(
        self,
        competitor_id: uuid.UUID,
        user_id: int,
        redis: RedisClient,
        queue: JobQueue,
        session: AsyncSession,
    ) -> Job:
        """
        Record an on-demand job and queue its first step. Ownership is checked
        before the daily limit, so a refused request does not use up a run. A job
        that cannot be queued is marked failed.
        """
        competitor = await self.competitor_repo.get_by_uuid(competitor_id, session)
        if not competitor or competitor.user_id != user_id:
            raise NotFound("Competitor not found")
        # Before the daily limit, so a refused request does not use up a run.
        if is_searching(competitor):
            raise CompetitorNotReady()

        user, limit = await self._daily_limit(user_id, session)
        key = daily_limit_key(user.uuid)
        used = await redis.increment(key, ttl=DAY_SECONDS)
        if used > limit:
            # A refused request is not counted, so a plan change counts true runs.
            await self._give_back(user.uuid, 1, redis)
            raise RateLimitExceeded("You have used all your research runs for today")

        [job] = await self._start([competitor], redis, queue, session, competitor)
        return job

    async def run_all(
        self,
        user_id: int,
        redis: RedisClient,
        queue: JobQueue,
        session: AsyncSession,
    ) -> tuple[list[Job], int]:
        """
        Run now (R-SCH-3): an on-demand job for every competitor, each using one
        of the daily runs. With too few left, none starts and none is used (D38).
        Returns the queued jobs and the number of competitors.
        """
        competitors = await self.competitor_repo.list_all_with_sources(user_id, session)
        if not competitors:
            return [], 0
        total = len(competitors)
        # Those still being searched for are left out, and use no run.
        competitors = [item for item in competitors if not is_searching(item)]
        count = len(competitors)
        if not count:
            return [], total
        user, limit = await self._daily_limit(user_id, session)
        used = await redis.increment(
            daily_limit_key(user.uuid), DAY_SECONDS, amount=count
        )
        if used > limit:
            await self._give_back(user.uuid, count, redis)
            raise RateLimitExceeded(
                f"Running all {count} competitors needs more research runs than "
                "you have left today"
            )
        return await self._start(competitors, redis, queue, session, user), total

    async def _daily_limit(
        self, user_id: int, session: AsyncSession
    ) -> tuple[User, int]:
        """The user, and the limit of the plan they have now (R-LIM-3)."""
        user = await self.user_repo.get_by_id(user_id, session)
        if user is None:
            raise NotFound("User not found")
        return user, limits_for(user.plan).runs_per_day

    async def _give_back(
        self, public_id: uuid.UUID, runs: int, redis: RedisClient
    ) -> None:
        # A failure is already logged, and must not hide what led here.
        with suppress(ServiceError):
            await redis.increment(daily_limit_key(public_id), DAY_SECONDS, amount=-runs)

    async def _start(
        self,
        competitors: list[Competitor],
        redis: RedisClient,
        queue: JobQueue,
        session: AsyncSession,
        target: Competitor | User,
    ) -> list[Job]:
        """
        Save a job for each competitor, then queue them. The ones that cannot be
        queued are marked failed; if none could be, the queue's error is raised.
        """
        added = [
            await add_job(
                competitor,
                TriggerSource.api,
                None,
                self.job_repo,
                self.checkpoint_repo,
                session,
            )
            for competitor in competitors
        ]
        # One row a request, committed with the jobs it creates.
        await record_user_action(
            session, competitors[0].user_id, UserAction.research_requested, target
        )
        await session.commit()

        queued: list[Job] = []
        for job, _ in added:
            try:
                await publish_step(queue, job.uuid, 0)
            except ServiceError:
                await self._fail_unqueued(added[len(queued) :], session)
                # Not counted: they will never run (R-LIM-4).
                await self._give_back(
                    competitors[0].user_uuid, len(added) - len(queued), redis
                )
                if not queued:
                    raise
                break
            await self.checkpoint_repo.mark_published(job.id, 0, session)
            await session.commit()
            queued.append(job)
        return queued

    async def _fail_unqueued(
        self, added: list[tuple[Job, JobCheckpoint]], session: AsyncSession
    ) -> None:
        for job, checkpoint in added:
            await self.checkpoint_repo.delete(checkpoint, session)
            await self.job_repo.update(
                job,
                {"status": JobStatus.failed, "completed_at": datetime.now(UTC)},
                session,
            )
        await session.commit()

    async def list_jobs(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Job], int]:
        items = await self.job_repo.list_by_user(user_id, limit, offset, session)
        total = await self.job_repo.count_by_user(user_id, session)
        return items, total

    async def get_job(
        self, job_id: uuid.UUID, user_id: int, session: AsyncSession
    ) -> Job:
        """Another user's job is "not found"."""
        job = await self.job_repo.get_by_uuid(job_id, session)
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
        competitor = await self.competitor_repo.get_by_uuid(competitor_id, session)
        if not competitor:
            raise NotFound("Competitor not found")
        state = initial_state(competitor, uuid.uuid4(), TriggerSource.api)
        # A run takes minutes: no transaction stays open while it does.
        await session.commit()
        with measure_usage() as usage:
            result = await run_research(state, clients)
        return ResearchRun(state=result, usage=usage)
