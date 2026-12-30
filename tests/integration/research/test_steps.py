"""
AC-JOB-4 and AC-JOB-5: research runs as steps that save their state, survive
repeated delivery and resume after a failure.
"""

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlmodel import select

from src.agent.clients import ResearchClients
from src.agent.fakes import FakeDeduplicator, FakeExtractor, FakeLLM, FakeSearch
from src.competitors.models import Competitor
from src.config import settings
from src.exceptions import AgentError, ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from src.reports.enums import ReportStatus
from src.reports.models import Report
from src.reports.repository import ReportRepository
from src.research.enums import JobStatus
from src.research.models import Job, JobCheckpoint
from src.research.runner import ResearchStepService
from src.research.service import ResearchService


class BrokenSummariser(FakeLLM):
    """Cannot summarise anything while `broken` is set."""

    broken = True

    async def call_summariser(self, system_prompt: str, source_content: str) -> str:
        if self.broken:
            raise AgentError("model down")
        return await super().call_summariser(system_prompt, source_content)


class SlowLLM(FakeLLM):
    """Waits at the first call until the test lets it go."""

    def __init__(self) -> None:
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def call_query_generator(self, system_prompt: str, competitor_context: str):
        self.started.set()
        await self.release.wait()
        return await super().call_query_generator(system_prompt, competitor_context)


class Worker:
    """Delivers queued messages the way a queue would, one at a time."""

    def __init__(self, job_queue, session_factory, llm=None, search=None) -> None:
        self.queue = job_queue
        self.sessions = session_factory
        self.llm = llm or FakeLLM()
        self.clients = ResearchClients(
            llm=self.llm,
            search=search or FakeSearch(),
            extractor=FakeExtractor(),
            deduplicator=FakeDeduplicator(),
        )
        self.delivered = 0

    async def deliver(self, job_id: uuid.UUID, sequence: int) -> None:
        @asynccontextmanager
        async def research_clients():
            yield self.clients

        await ResearchStepService().run_step(
            job_id, sequence, self.queue, self.sessions, research_clients
        )

    async def deliver_next(self) -> None:
        task, payload, _ = self.queue.messages[self.delivered]
        assert task == JobTask.research_step
        await self.deliver(uuid.UUID(payload["job_id"]), payload["sequence"])
        self.delivered += 1

    async def drain(self, times_each: int = 1) -> None:
        """Run every research step. Report deliveries are not research."""
        while self.delivered < len(self.queue.messages):
            task, payload, _ = self.queue.messages[self.delivered]
            for _ in range(times_each if task == JobTask.research_step else 0):
                await self.deliver(uuid.UUID(payload["job_id"]), payload["sequence"])
            self.delivered += 1


@pytest.fixture
async def competitor(db_session, current_user):
    row = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(row)
    await db_session.commit()
    return row


@pytest.fixture
async def start(competitor, current_user, redis_client, job_queue, session_factory):
    from src.providers.redis_client import RedisClient

    async def trigger() -> uuid.UUID:
        async with session_factory() as session:
            job = await ResearchService().trigger(
                competitor.uuid,
                current_user.id,
                RedisClient(redis_client),
                job_queue,
                session,
            )
            return job.uuid

    return trigger


async def load(session_factory, job_id) -> tuple[Job, JobCheckpoint | None, list]:
    async with session_factory() as session:
        job = (await session.exec(select(Job).where(Job.uuid == job_id))).one()
        checkpoint = await session.get(JobCheckpoint, job.id)
        reports = await session.exec(select(Report).where(Report.job_id == job.id))
        return job, checkpoint, list(reports.all())


async def test_trigger_saves_the_start_and_publishes_the_first_step(
    start, job_queue, session_factory
):
    job_id = await start()

    assert job_queue.messages == [
        (
            "research-step",
            {"job_id": str(job_id), "sequence": 0},
            f"research-{job_id}-0",
        )
    ]
    job, checkpoint, _ = await load(session_factory, job_id)
    assert job.status == JobStatus.pending
    assert (checkpoint.step, checkpoint.sequence) == ("gather", 0)
    assert checkpoint.state["competitor_name"] == "Acme"


async def test_trigger_when_the_queue_is_down_fails_the_job(
    auth_client, competitor, job_queue
):
    job_queue.error = ServiceError("The job queue is unavailable")

    response = await auth_client.post(
        "/api/v1/research/trigger", json={"competitor_id": str(competitor.uuid)}
    )

    assert response.status_code == 500
    assert response.json()["err_code"] == "service_error"
    [job] = (await auth_client.get("/api/v1/research/jobs")).json()["data"]
    assert job["status"] == "failed"
    assert job["completed_at"]


async def test_run_step_whole_job_saves_one_report(start, job_queue, session_factory):
    job_id = await start()
    worker = Worker(job_queue, session_factory)

    await worker.drain()

    job, checkpoint, [report] = await load(session_factory, job_id)
    assert job.status == JobStatus.completed
    assert job.started_at <= job.completed_at
    assert checkpoint is None
    assert report.status == ReportStatus.completed
    assert "## Executive Summary" in report.content
    assert (report.user_id, report.competitor_id) == (job.user_id, job.competitor_id)
    assert report.sources_count > 0
    assert report.quality_score == 4.25
    # gather, summarise, write, check, evaluate, then the email
    assert [payload.get("sequence") for _, payload, _ in job_queue.messages] == [
        0,
        1,
        2,
        3,
        4,
        None,
    ]
    assert job_queue.messages[-1][:2] == (
        JobTask.report_delivery,
        {"report_id": str(report.uuid)},
    )
    assert worker.llm.roles.count("query_generator") == 1
    assert worker.llm.roles.count("synthesis") == 1


async def test_run_step_every_delivery_repeated_creates_one_report(
    start, job_queue, session_factory
):
    job_id = await start()
    worker = Worker(job_queue, session_factory)

    await worker.drain(times_each=2)
    await worker.deliver(job_id, 0)
    await worker.deliver(job_id, 4)

    job, _, reports = await load(session_factory, job_id)
    assert job.status == JobStatus.completed
    assert len(reports) == 1
    assert worker.llm.roles.count("query_generator") == 1
    assert worker.llm.roles.count("synthesis") == 1
    assert worker.llm.roles.count("evaluator") == 1


async def test_run_step_failed_step_resumes_from_the_saved_state(
    start, job_queue, session_factory
):
    job_id = await start()
    llm = BrokenSummariser()
    worker = Worker(job_queue, session_factory, llm)
    await worker.deliver_next()

    with pytest.raises(JobStepFailed):
        await worker.deliver_next()
    job, checkpoint, _ = await load(session_factory, job_id)
    assert job.status == JobStatus.running
    assert (checkpoint.step, checkpoint.attempts) == ("summarise", 1)
    assert checkpoint.lease_token is None

    llm.broken = False
    await worker.drain()

    job, _, reports = await load(session_factory, job_id)
    assert job.status == JobStatus.completed
    assert len(reports) == 1
    assert llm.roles.count("query_generator") == 1


async def test_run_step_that_keeps_failing_fails_the_job_after_its_attempts(
    start, job_queue, session_factory
):
    job_id = await start()
    worker = Worker(job_queue, session_factory, BrokenSummariser())
    await worker.deliver_next()
    published = len(job_queue.messages)

    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await worker.deliver(job_id, 1)
    await worker.deliver(job_id, 1)  # the last attempt is accepted

    job, checkpoint, reports = await load(session_factory, job_id)
    assert job.status == JobStatus.failed
    assert job.completed_at
    assert checkpoint is None
    assert reports == []
    await worker.deliver(job_id, 1)  # a late delivery changes nothing
    assert len(job_queue.messages) == published


async def test_run_step_that_cannot_be_saved_fails_the_job_after_its_attempts(
    start, job_queue, session_factory
):
    """The step works, but its result is refused every time."""
    job_id = await start()
    worker = Worker(job_queue, session_factory)
    for _ in range(4):  # up to the last step, which saves the report
        await worker.deliver_next()

    with patch.object(ReportRepository, "create", side_effect=RuntimeError("refused")):
        for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
            with pytest.raises(JobStepFailed):
                await worker.deliver(job_id, 4)
            _, checkpoint, _ = await load(session_factory, job_id)
            assert checkpoint.lease_token is None
        await worker.deliver(job_id, 4)  # the last attempt is accepted

    job, checkpoint, reports = await load(session_factory, job_id)
    assert job.status == JobStatus.failed
    assert checkpoint is None and reports == []


async def test_run_step_without_usable_sources_fails_at_once(
    start, job_queue, session_factory
):
    class NoResults(FakeSearch):
        async def search(self, *args, **kwargs) -> list[dict]:
            return []

    job_id = await start()
    worker = Worker(job_queue, session_factory, search=NoResults())

    await worker.drain()  # rounds without sources, then gives up without an error

    job, checkpoint, reports = await load(session_factory, job_id)
    assert job.status == JobStatus.failed
    assert checkpoint is None and reports == []
    assert len(job_queue.messages) == settings.MAX_RESEARCH_LOOPS


async def test_run_step_over_its_time_limit_is_a_failed_attempt(
    start, job_queue, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "JOB_STEP_TIMEOUT_SECONDS", 0.05)
    job_id = await start()

    with pytest.raises(JobStepFailed):
        await Worker(job_queue, session_factory, SlowLLM()).deliver(job_id, 0)

    _, checkpoint, _ = await load(session_factory, job_id)
    assert (checkpoint.attempts, checkpoint.sequence) == (1, 0)


async def test_run_step_next_step_not_published_is_published_on_redelivery(
    start, job_queue, session_factory
):
    job_id = await start()
    worker = Worker(job_queue, session_factory)
    job_queue.error = ServiceError("down")

    with pytest.raises(JobStepFailed):
        await worker.deliver(job_id, 0)
    job_queue.error = None
    await worker.deliver(job_id, 0)

    assert job_queue.messages[-1][1] == {"job_id": str(job_id), "sequence": 1}
    assert worker.llm.roles.count("query_generator") == 1


async def set_lease(session_factory, job_id, attempts: int, expires_in: int) -> None:
    """As left behind by a delivery that is running, or whose process was killed."""
    async with session_factory() as session:
        job = (await session.exec(select(Job).where(Job.uuid == job_id))).one()
        checkpoint = await session.get(JobCheckpoint, job.id)
        checkpoint.attempts = attempts
        checkpoint.lease_token = uuid.uuid4()
        checkpoint.lease_until = datetime.now(UTC) + timedelta(seconds=expires_in)
        await session.commit()


async def test_run_step_held_by_another_delivery_is_busy(
    start, job_queue, session_factory
):
    job_id = await start()
    await set_lease(session_factory, job_id, attempts=1, expires_in=60)
    worker = Worker(job_queue, session_factory)

    with pytest.raises(JobStepBusy) as busy:
        await worker.deliver(job_id, 0)

    assert 0 < busy.value.retry_after <= 61
    assert worker.llm.roles == []


@pytest.mark.parametrize(
    "attempts, final_status",
    [(1, JobStatus.running), (settings.JOB_STEP_ATTEMPTS, JobStatus.failed)],
)
async def test_run_step_abandoned_by_a_killed_process(
    start, job_queue, session_factory, attempts, final_status
):
    job_id = await start()
    await set_lease(session_factory, job_id, attempts, expires_in=-1)

    await Worker(job_queue, session_factory).deliver(job_id, 0)

    job, _, _ = await load(session_factory, job_id)
    assert job.status == final_status


async def test_run_step_that_lost_its_lease_saves_nothing(
    start, job_queue, session_factory
):
    job_id = await start()

    class Overtaken(FakeSearch):
        async def search(self, *args, **kwargs):
            if not self.queries:
                await set_lease(session_factory, job_id, attempts=2, expires_in=60)
            return await super().search(*args, **kwargs)

    class OneAtATime(Overtaken):
        lock = asyncio.Lock()

        async def search(self, *args, **kwargs):
            async with self.lock:
                return await super().search(*args, **kwargs)

    await Worker(job_queue, session_factory, search=OneAtATime()).deliver(job_id, 0)

    _, checkpoint, _ = await load(session_factory, job_id)
    assert (checkpoint.sequence, checkpoint.attempts) == (0, 2)
    assert len(job_queue.messages) == 1


@pytest.mark.parametrize("sequence", [1, 7])
async def test_run_step_ahead_of_the_job_is_ignored(
    start, job_queue, session_factory, sequence
):
    job_id = await start()
    worker = Worker(job_queue, session_factory)

    await worker.deliver(job_id, sequence)

    assert worker.llm.roles == []
    assert len(job_queue.messages) == 1


async def test_run_step_for_a_deleted_competitor_does_nothing(
    start, job_queue, session_factory, competitor, db_session
):
    job_id = await start()
    await db_session.delete(await db_session.get(Competitor, competitor.id))
    await db_session.commit()
    worker = Worker(job_queue, session_factory)

    await worker.deliver(job_id, 0)

    assert worker.llm.roles == []


async def test_run_step_delivered_twice_at_once_runs_once(
    committing_engine, committing_user, committing_session, redis_client, job_queue
):
    from sqlmodel.ext.asyncio.session import AsyncSession

    from src.providers.redis_client import RedisClient

    def sessions():
        return AsyncSession(committing_engine, expire_on_commit=False)

    competitor = Competitor(
        user_id=committing_user.id, name="Acme", main_url="https://acme.example"
    )
    committing_session.add(competitor)
    await committing_session.commit()
    job = await ResearchService().trigger(
        competitor.uuid,
        committing_user.id,
        RedisClient(redis_client),
        job_queue,
        committing_session,
    )
    llm = SlowLLM()
    worker = Worker(job_queue, sessions, llm)

    first = asyncio.create_task(worker.deliver(job.uuid, 0))
    await asyncio.wait_for(llm.started.wait(), 5)
    with pytest.raises(JobStepBusy):
        await worker.deliver(job.uuid, 0)
    llm.release.set()
    await first

    assert llm.roles.count("query_generator") == 1
    assert len(job_queue.messages) == 2


async def test_trigger_saves_the_competitors_product_in_the_state(
    start, session_factory, current_user, db_session, competitor
):
    """R-PRD-10: research starts knowing which product it is for."""
    from src.products.models import Product

    product = await db_session.get(Product, competitor.product_id)
    product.website = "https://product.example"
    product.description = "Answers tickets."
    db_session.add(product)
    await db_session.commit()

    job_id = await start()

    _, checkpoint, _ = await load(session_factory, job_id)
    assert checkpoint.state["product"] == {
        "id": str(product.uuid),
        "name": product.name,
        "website": "https://product.example",
        "description": "Answers tickets.",
    }
