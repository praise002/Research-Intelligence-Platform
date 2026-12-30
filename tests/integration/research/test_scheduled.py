"""AC-SCH-2, 3 and 4: due schedules start staggered research jobs, once."""

import asyncio
import json
from datetime import UTC, datetime, time, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.config import settings
from src.db.models import Competitor, Job, JobCheckpoint, Schedule
from src.exceptions import ServiceError
from src.jobs.enums import JobTask
from src.research.scheduled import ScheduledResearchService
from tests.integration.research.test_job_endpoints import post, sign

# A Monday, on a five-minute boundary.
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


@pytest.fixture
def add_schedule(db_session, current_user):
    """An active daily schedule, due now, with its competitors."""

    async def add(user=None, competitors: int = 1, **fields) -> Schedule:
        user = user or current_user
        for number in range(competitors):
            db_session.add(
                Competitor(
                    user_id=user.id,
                    name=f"Rival {number}",
                    main_url="https://rival.example",
                )
            )
        row = Schedule(
            user_id=user.id,
            **{
                "frequency": "daily",
                "day_of_week": None,
                "status": "active",
                "next_run_at": NOW,
                **fields,
            },
        )
        db_session.add(row)
        await db_session.commit()
        return row

    return add


@pytest.fixture
def dispatch(job_queue, session_factory):
    async def run(now: datetime = NOW) -> None:
        await ScheduledResearchService().dispatch(job_queue, session_factory, now)

    return run


async def jobs(session_factory, user_id=None) -> list[Job]:
    async with session_factory() as session:
        query = select(Job).order_by(col(Job.created_at))
        if user_id:
            query = query.where(Job.user_id == user_id)
        return list((await session.exec(query)).all())


async def reload(session_factory, row: Schedule) -> Schedule:
    async with session_factory() as session:
        return await session.get(Schedule, row.id)


def queued(job_queue) -> list[str]:
    return [payload["job_id"] for _, payload, _ in job_queue.messages]


async def test_dispatch_due_schedule_starts_one_job_per_competitor(
    add_schedule, dispatch, job_queue, session_factory
):
    row = await add_schedule(competitors=3)

    await dispatch()

    started = await jobs(session_factory)
    assert len({job.competitor_id for job in started}) == 3
    assert {(job.job_type, job.status) for job in started} == {("scheduled", "pending")}
    assert sorted(queued(job_queue)) == sorted(str(job.uuid) for job in started)
    assert {task for task, _, _ in job_queue.messages} == {JobTask.research_step}
    async with session_factory() as session:
        checkpoint = await session.get(JobCheckpoint, started[0].id)
    assert checkpoint.published
    assert checkpoint.state["trigger_source"] == "schedule"
    row = await reload(session_factory, row)
    assert row.last_run_at == NOW
    assert row.next_run_at == datetime(2027, 1, 5, 8, tzinfo=UTC)


async def test_dispatch_repeated_starts_a_due_schedule_once(
    add_schedule, dispatch, job_queue, session_factory
):
    await add_schedule()

    for minutes in (0, 0, 5, 60):
        await dispatch(NOW + minutes * MINUTE)

    assert len(await jobs(session_factory)) == 1
    assert len(job_queue.messages) == 1


async def test_dispatch_before_the_time_starts_nothing(
    add_schedule, dispatch, session_factory
):
    await add_schedule()

    await dispatch(NOW - MINUTE)

    assert await jobs(session_factory) == []


async def test_dispatch_every_tick_across_clock_change_runs_once_a_day(
    add_schedule, dispatch, job_queue, session_factory
):
    """01:30 in London happens twice on 31 October 2027."""
    await add_schedule(
        scheduled_time=time(1, 30),
        timezone="Europe/London",
        next_run_at=datetime(2027, 10, 31, 0, 30, tzinfo=UTC),
    )
    now = datetime(2027, 10, 30, 23, 0, tzinfo=UTC)

    while now < datetime(2027, 10, 31, 4, 0, tzinfo=UTC):
        await dispatch(now)
        now += 5 * MINUTE

    assert len(job_queue.messages) == 1


async def test_dispatch_after_an_outage_runs_once_then_resumes(
    add_schedule, dispatch, session_factory
):
    row = await add_schedule(next_run_at=NOW - timedelta(days=3))

    await dispatch()
    await dispatch(NOW + 5 * MINUTE)

    assert len(await jobs(session_factory)) == 1
    assert (await reload(session_factory, row)).next_run_at > NOW


async def test_dispatch_paused_schedule_starts_nothing(
    add_schedule, dispatch, session_factory
):
    await add_schedule(status="paused")

    await dispatch()

    assert await jobs(session_factory) == []


async def test_dispatch_disabled_user_starts_nothing(
    add_schedule, dispatch, db_session, current_user, session_factory
):
    await add_schedule()
    current_user.is_active = False
    db_session.add(current_user)
    await db_session.commit()

    await dispatch()

    assert await jobs(session_factory) == []


async def test_dispatch_without_competitors_moves_on_without_using_the_day(
    add_schedule, dispatch, session_factory
):
    row = await add_schedule(competitors=0)

    await dispatch()

    row = await reload(session_factory, row)
    assert row.next_run_at > NOW
    assert row.last_run_at is None


async def test_dispatch_active_schedule_without_next_run_only_sets_it(
    add_schedule, dispatch, session_factory
):
    """A schedule activated before next runs were stored."""
    row = await add_schedule(next_run_at=None)

    await dispatch()

    assert await jobs(session_factory) == []
    assert (await reload(session_factory, row)).next_run_at > NOW


async def test_dispatch_staggers_jobs_by_group_size_and_interval(
    add_schedule, dispatch, job_queue, monkeypatch
):
    monkeypatch.setattr(settings, "SCHEDULE_GROUP_SIZE", 2)
    await add_schedule(competitors=5)
    totals = []

    for minutes in (0, 1, 4, 5, 9, 10, 15):
        await dispatch(NOW + minutes * MINUTE)
        totals.append(len(job_queue.messages))

    assert totals == [2, 2, 2, 4, 4, 5, 5]
    assert len(set(queued(job_queue))) == 5


async def test_dispatch_staggers_groups_across_users_and_ticks(
    add_schedule, dispatch, job_queue, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "SCHEDULE_GROUP_SIZE", 2)
    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.commit()
    await add_schedule(competitors=3)
    await add_schedule(user=other, competitors=3, next_run_at=NOW + 5 * MINUTE)
    totals = []

    for minutes in (0, 5, 10):
        await dispatch(NOW + minutes * MINUTE)
        totals.append(len(job_queue.messages))

    # The second user's jobs fill the room left in the next group.
    assert totals == [2, 4, 6]


async def test_dispatch_queue_down_releases_the_jobs_later(
    add_schedule, dispatch, job_queue, session_factory
):
    await add_schedule(competitors=2)
    job_queue.error = ServiceError("down")

    await dispatch()

    assert {job.status for job in await jobs(session_factory)} == {"pending"}
    job_queue.error = None
    await dispatch(NOW + 5 * MINUTE)
    assert len(job_queue.messages) == 2
    assert len(await jobs(session_factory)) == 2


async def test_dispatch_leaves_on_demand_jobs_alone(
    auth_client: AsyncClient, add_schedule, dispatch, job_queue, db_session
):
    await add_schedule(status="paused")
    competitor = (await db_session.exec(select(Competitor))).one()
    await auth_client.post(
        "/api/v1/research/trigger", json={"competitor_id": str(competitor.uuid)}
    )

    await dispatch(datetime.now(UTC) + timedelta(days=1))

    assert len(job_queue.messages) == 1


async def test_dispatch_scheduled_job_runs_to_a_report(
    add_schedule, dispatch, job_queue, session_factory
):
    from tests.integration.research.test_steps import Worker, load

    await add_schedule()
    await dispatch()

    await Worker(job_queue, session_factory).drain()

    [job] = await jobs(session_factory)
    job, _, reports = await load(session_factory, job.uuid)
    assert job.status == "completed"
    assert len(reports) == 1


async def test_dispatch_at_the_same_moment_starts_a_schedule_once(
    committing_engine, committing_user, committing_session: AsyncSession, job_queue
):
    committing_session.add(
        Competitor(
            user_id=committing_user.id, name="R", main_url="https://rival.example"
        )
    )
    committing_session.add(
        Schedule(
            user_id=committing_user.id,
            frequency="daily",
            status="active",
            next_run_at=NOW,
        )
    )
    await committing_session.commit()

    def factory() -> AsyncSession:
        return AsyncSession(committing_engine, expire_on_commit=False)

    await asyncio.gather(
        *(ScheduledResearchService().dispatch(job_queue, factory, NOW) for _ in "abc")
    )

    assert len(await jobs(factory, committing_user.id)) == 1


async def test_schedule_dispatch_endpoint_runs_only_for_a_signed_call(
    app, client: AsyncClient
):
    from src.jobs.dependencies import get_job_dispatcher

    calls = []

    class Recorder:
        async def run(self, task, message) -> None:
            calls.append(task)

    app.dependency_overrides[get_job_dispatcher] = lambda: Recorder()
    path = f"/api/v1/jobs/{JobTask.schedule_dispatch}"
    body = json.dumps({}).encode()

    unsigned = await post(client, body, None, path)
    signed = await post(client, body, sign(body, path), path)

    assert (unsigned.status_code, signed.status_code) == (401, 200)
    assert calls == [JobTask.schedule_dispatch]


async def test_schedule_dispatch_message_reaches_the_service(job_queue, monkeypatch):
    from src.jobs.dispatch import MESSAGES, build_dispatcher

    calls = []

    async def record(self, queue, session_factory, now=None) -> None:
        calls.append(queue)

    monkeypatch.setattr(ScheduledResearchService, "dispatch", record)
    task = JobTask.schedule_dispatch

    await build_dispatcher(None, job_queue).run(task, MESSAGES[task]())

    assert calls == [job_queue]


def test_celery_runs_the_dispatch_once_per_group_interval():
    from src.tasks.celery_app import RUN_JOB, app

    entry = app.conf.beat_schedule["schedule-dispatch"]

    assert entry["task"] == RUN_JOB
    assert entry["schedule"] == settings.SCHEDULE_GROUP_INTERVAL_MINUTES * 60
    assert entry["args"] == [str(JobTask.schedule_dispatch), {}]


async def test_dispatch_schedule_that_cannot_start_blocks_no_other(
    add_schedule, dispatch, job_queue, db_session, session_factory
):
    """A stored zone can stop existing when the time zone data changes."""
    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.commit()
    broken = await add_schedule(timezone="Gone/Zone", next_run_at=NOW - MINUTE)
    await add_schedule(user=other)

    await dispatch()

    assert [job.user_id for job in await jobs(session_factory)] == [other.id]
    assert len(job_queue.messages) == 1
    # Nothing of the broken one was saved, so it is tried again.
    assert (await reload(session_factory, broken)).next_run_at == NOW - MINUTE


@pytest.mark.parametrize(
    "name",
    [
        "SCHEDULE_GROUP_SIZE",
        "SCHEDULE_GROUP_INTERVAL_MINUTES",
        "ALERT_SCAN_INTERVAL_HOURS",
        "MAX_ALERTS_PER_SCAN",
    ],
)
def test_settings_timer_values_must_be_at_least_one(name: str, monkeypatch):
    from pydantic import ValidationError

    from src.config import Settings

    monkeypatch.setenv(name, "0")

    with pytest.raises(ValidationError, match=name):
        Settings()


async def test_live_clients_give_scans_uncached_search_and_pages(redis_client):
    from src.providers.page_extractor import WebPageExtractor
    from src.providers.serper_client import SerperClient
    from src.research.caching import CachedExtractor, CachedSearch
    from src.research.clients import live_research_clients

    async with live_research_clients(redis_client) as clients:
        assert isinstance(clients.search, CachedSearch)
        assert isinstance(clients.extractor, CachedExtractor)
        assert isinstance(clients.fresh_search, SerperClient)
        assert isinstance(clients.fresh_extractor, WebPageExtractor)


async def test_dispatch_runs_a_competitor_whose_pages_are_still_being_found_with_a_warning(
    add_schedule, dispatch, db_session, session_factory
):
    """Nobody is there to ask again, so it runs, and the report says why it is weaker."""
    await add_schedule(competitors=2)
    waiting = (await db_session.exec(select(Competitor))).first()
    waiting.discovery_status = "discovering"
    waiting.discovery_requested_at = NOW - MINUTE
    db_session.add(waiting)
    await db_session.commit()

    await dispatch()

    started = await jobs(session_factory)
    assert len(started) == 2
    async with session_factory() as session:
        states = {
            job.competitor_id: (await session.get(JobCheckpoint, job.id)).state
            for job in started
        }
    assert any("still being found" in w for w in states[waiting.id]["warnings"])
    others = [state for key, state in states.items() if key != waiting.id]
    assert all(state["warnings"] == [] for state in others)
