"""AC-SCH-3: pausing a schedule cancels the jobs still waiting their turn (D43)."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.config import settings
from src.db.models import Competitor, Job, JobCheckpoint, Report, Schedule
from src.exceptions import ServiceError
from src.research.scheduled import ScheduledResearchService
from tests.integration.research.test_steps import Worker

URL = "/api/v1/schedule"
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=30)


@pytest.fixture
def add_schedule(db_session, current_user):
    """An active daily schedule, due now, with its competitors."""

    async def add(user=None, competitors: int = 3) -> None:
        user = user or current_user
        for number in range(competitors):
            db_session.add(
                Competitor(
                    user_id=user.id,
                    name=f"Rival {number}",
                    main_url="https://rival.example",
                )
            )
        db_session.add(
            Schedule(
                user_id=user.id,
                frequency="daily",
                day_of_week=None,
                status="active",
                next_run_at=NOW,
            )
        )
        await db_session.commit()

    return add


@pytest.fixture
def dispatch(job_queue, session_factory):
    async def run(now: datetime = NOW) -> None:
        await ScheduledResearchService().dispatch(job_queue, session_factory, now)

    return run


@pytest.fixture(autouse=True)
def groups_of_one(monkeypatch):
    monkeypatch.setattr(settings, "SCHEDULE_GROUP_SIZE", 1)


async def jobs(session_factory, user_id=None) -> list[Job]:
    async with session_factory() as session:
        query = select(Job)
        if user_id:
            query = query.where(Job.user_id == user_id)
        return list((await session.exec(query)).all())


async def checkpoints(session_factory) -> list[JobCheckpoint]:
    async with session_factory() as session:
        return list((await session.exec(select(JobCheckpoint))).all())


async def test_pause_cancels_waiting_jobs_and_keeps_the_released_one(
    auth_client: AsyncClient, add_schedule, dispatch, job_queue, session_factory
):
    await add_schedule()
    await dispatch()
    [(_, payload, _)] = job_queue.messages

    response = await auth_client.patch(URL, json={"status": "paused"})
    await dispatch(LATER)

    assert response.status_code == 200
    statuses = {str(job.uuid): job.status for job in await jobs(session_factory)}
    assert statuses.pop(payload["job_id"]) == "pending"
    assert list(statuses.values()) == ["cancelled", "cancelled"]
    assert len(job_queue.messages) == 1
    [left] = await checkpoints(session_factory)
    assert left.job_id in {
        job.id
        for job in await jobs(session_factory)
        if str(job.uuid) == payload["job_id"]
    }


async def test_pause_cancelled_job_shows_its_status_and_time(
    auth_client: AsyncClient, add_schedule, dispatch
):
    await add_schedule(competitors=2)
    await dispatch()

    await auth_client.patch(URL, json={"status": "paused"})

    listed = (await auth_client.get("/api/v1/research/jobs")).json()["data"]
    [cancelled] = [job for job in listed if job["status"] == "cancelled"]
    assert cancelled["completed_at"]


async def test_pause_then_resume_does_not_bring_cancelled_jobs_back(
    auth_client: AsyncClient, add_schedule, dispatch, job_queue
):
    await add_schedule()
    await dispatch()

    await auth_client.patch(URL, json={"status": "paused"})
    await auth_client.patch(URL, json={"status": "active"})
    await dispatch(LATER)

    assert len(job_queue.messages) == 1


async def test_pause_leaves_other_users_jobs_and_run_now_jobs(
    auth_client: AsyncClient,
    add_schedule,
    dispatch,
    job_queue,
    db_session,
    session_factory,
):
    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.commit()
    await add_schedule(user=other, competitors=2)
    await add_schedule(competitors=1)
    await auth_client.post(f"{URL}/run-now")
    job_queue.error = ServiceError("down")
    await dispatch()
    job_queue.error = None

    await auth_client.patch(URL, json={"status": "paused"})

    assert {job.status for job in await jobs(session_factory, other.id)} == {"pending"}
    own = {
        job.job_type: job.status
        for job in await jobs(session_factory)
        if job.user_id != other.id
    }
    assert own == {"on_demand": "pending", "scheduled": "cancelled"}


async def test_other_change_to_active_schedule_cancels_nothing(
    auth_client: AsyncClient, add_schedule, dispatch, session_factory
):
    await add_schedule()
    await dispatch()

    await auth_client.patch(URL, json={"scheduled_time": "09:00"})

    assert {job.status for job in await jobs(session_factory)} == {"pending"}


async def test_pause_cancels_a_waiting_scan_which_runs_after_resuming(
    auth_client: AsyncClient,
    add_schedule,
    dispatch,
    job_queue,
    db_session,
    current_user,
    session_factory,
):
    await add_schedule(competitors=1)
    competitor = (await db_session.exec(select(Competitor))).one()
    [schedule] = (await db_session.exec(select(Schedule))).all()
    schedule.next_run_at = NOW + timedelta(days=365)
    db_session.add(schedule)
    db_session.add(
        Report(user_id=current_user.id, competitor_id=competitor.id, content="r")
    )
    await db_session.commit()
    job_queue.error = ServiceError("down")
    await dispatch()
    job_queue.error = None

    await auth_client.patch(URL, json={"status": "paused"})
    await auth_client.patch(URL, json={"status": "active"})
    await dispatch(LATER)

    statuses = sorted(job.status for job in await jobs(session_factory))
    assert statuses == ["cancelled", "pending"]
    assert len(job_queue.messages) == 1


async def test_pause_cancelled_job_ignores_a_late_message(
    auth_client: AsyncClient, add_schedule, dispatch, job_queue, session_factory
):
    await add_schedule(competitors=1)
    job_queue.error = ServiceError("down")
    await dispatch()
    job_queue.error = None
    [job] = await jobs(session_factory)
    await auth_client.patch(URL, json={"status": "paused"})
    worker = Worker(job_queue, session_factory)

    await worker.deliver(job.uuid, 0)

    assert [job.status for job in await jobs(session_factory)] == ["cancelled"]
    assert worker.llm.roles == []


async def test_dispatch_passes_over_scans_while_the_schedule_is_being_changed(
    committing_engine, committing_user, committing_session: AsyncSession, job_queue
):
    """Otherwise a pause could finish just before the new scan job is saved."""
    competitor = Competitor(
        user_id=committing_user.id, name="R", main_url="https://rival.example"
    )
    committing_session.add(competitor)
    committing_session.add(
        Schedule(
            user_id=committing_user.id,
            status="active",
            next_run_at=NOW + timedelta(days=365),
        )
    )
    await committing_session.commit()
    committing_session.add(
        Report(user_id=committing_user.id, competitor_id=competitor.id, content="r")
    )
    await committing_session.commit()

    def factory() -> AsyncSession:
        return AsyncSession(committing_engine, expire_on_commit=False)

    async with factory() as holder:
        await holder.exec(
            select(Schedule)
            .where(Schedule.user_id == committing_user.id)
            .with_for_update()
        )
        await ScheduledResearchService().dispatch(job_queue, factory, NOW)

    assert await jobs(factory, committing_user.id) == []
