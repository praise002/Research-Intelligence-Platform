"""AC-OPS-5 (R-OPS-6): cleanup removes only expired rows."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.jobs.dispatch import MESSAGES, build_dispatcher
from src.jobs.enums import JobTask
from src.research.enums import JobStatus

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
YEAR_AGO = datetime(2025, 11, 29, 12, tzinfo=UTC)
SECOND = timedelta(seconds=1)


@pytest.fixture
async def competitor(db_session, current_user):
    from src.db.models import Competitor

    row = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(row)
    await db_session.commit()
    return row


@pytest.fixture
def clean(redis_client, session_factory):
    from src.auth.redis import RedisService
    from src.privacy.retention import RetentionService

    async def run(now: datetime = NOW) -> None:
        await RetentionService().run(session_factory, RedisService(redis_client), now)

    return run


@pytest.fixture
def save(db_session, competitor):
    async def row(model, **fields):
        saved = model(user_id=competitor.user_id, competitor_id=competitor.id, **fields)
        db_session.add(saved)
        await db_session.commit()
        return saved

    return row


async def kept(session_factory, model) -> set:
    async with session_factory() as session:
        return set((await session.exec(select(model.uuid))).all())


async def test_run_removes_reports_older_than_twelve_months(
    save, clean, session_factory, db_session
):
    from src.db.models import Feedback, Report

    expired = await save(Report, content="old", created_at=YEAR_AGO - SECOND)
    on_the_line = await save(Report, content="line", created_at=YEAR_AGO)
    recent = await save(Report, content="new", created_at=NOW)
    db_session.add(Feedback(report_id=expired.id, user_id=expired.user_id, rating=4))
    await db_session.commit()

    await clean()

    assert await kept(session_factory, Report) == {on_the_line.uuid, recent.uuid}
    assert await kept(session_factory, Feedback) == set()


async def test_run_keeps_the_newest_report_of_each_competitor(
    save, clean, session_factory, db_session, current_user
):
    from src.db.models import Competitor, Report

    older = await save(Report, content="a", created_at=YEAR_AGO - timedelta(days=60))
    newest = await save(Report, content="b", created_at=YEAR_AGO - timedelta(days=30))
    other = Competitor(
        user_id=current_user.id, name="Globex", main_url="https://globex.example"
    )
    db_session.add(other)
    await db_session.flush()
    only = Report(
        user_id=current_user.id,
        competitor_id=other.id,
        content="c",
        created_at=YEAR_AGO - timedelta(days=900),
    )
    db_session.add(only)
    await db_session.commit()

    await clean()

    assert await kept(session_factory, Report) == {newest.uuid, only.uuid}
    assert older.uuid not in await kept(session_factory, Report)


async def test_run_removes_alerts_older_than_twelve_months(
    save, clean, session_factory
):
    from src.db.models import Alert

    fields = {"signal_type": "pricing", "content": "x"}
    await save(Alert, **fields, created_at=YEAR_AGO - SECOND)
    recent = await save(Alert, **fields, created_at=YEAR_AGO)

    await clean()

    assert await kept(session_factory, Alert) == {recent.uuid}


async def test_run_removes_finished_jobs_after_ninety_days(
    save, clean, session_factory
):
    from src.db.models import Job, Report

    old = NOW - timedelta(days=90) - SECOND
    expired = [
        await save(Job, status=status, created_at=old, completed_at=old)
        for status in (JobStatus.completed, JobStatus.failed, JobStatus.cancelled)
    ]
    # Without an end time, its age counts from when it was made.
    expired.append(await save(Job, status=JobStatus.failed, created_at=old))
    stay = [
        await save(Job, status=JobStatus.pending, created_at=old),
        await save(Job, status=JobStatus.running, created_at=old),
        await save(
            Job,
            status=JobStatus.completed,
            created_at=old,
            completed_at=NOW - timedelta(days=89),
        ),
    ]
    report = await save(Report, content="kept", job_id=expired[0].id, created_at=NOW)

    await clean()

    assert await kept(session_factory, Job) == {job.uuid for job in stay}
    async with session_factory() as session:
        assert (await session.get(Report, report.id)).job_id is None


async def test_run_twice_changes_nothing_more(save, clean, session_factory):
    from src.db.models import Report

    await save(Report, content="old", created_at=YEAR_AGO - SECOND)
    recent = await save(Report, content="new", created_at=NOW)

    await clean()
    await clean()

    assert await kept(session_factory, Report) == {recent.uuid}


@pytest.mark.parametrize(
    "now, cutoff",
    [
        (datetime(2028, 2, 29, tzinfo=UTC), datetime(2027, 2, 28, tzinfo=UTC)),
        (datetime(2026, 3, 31, tzinfo=UTC), datetime(2025, 3, 31, tzinfo=UTC)),
    ],
)
def test_months_before_ends_on_a_real_day(now: datetime, cutoff: datetime):
    from src.privacy.pipes import months_before

    assert months_before(now, 12) == cutoff


async def test_dispatched_retention_task_cleans(
    save, session_factory, redis_client, job_queue, monkeypatch
):
    from src.db.models import Report

    monkeypatch.setattr("src.jobs.dispatch.session_factory", session_factory)
    long_ago = datetime.now(UTC) - timedelta(days=800)
    await save(Report, content="old", created_at=long_ago)
    recent = await save(Report, content="new", created_at=datetime.now(UTC))
    task = JobTask.retention

    await build_dispatcher(redis_client, job_queue).run(task, MESSAGES[task]())

    assert await kept(session_factory, Report) == {recent.uuid}


async def test_retention_call_without_signature_is_401(client: AsyncClient):
    response = await client.post("/api/v1/jobs/retention", json={})

    assert response.status_code == 401


def test_worker_runs_retention_daily():
    from src.tasks.celery_app import app

    entry = app.conf.beat_schedule["retention"]

    assert entry["args"] == [str(JobTask.retention), {}]
    assert (entry["schedule"].hour, entry["schedule"].minute) == ({3}, {0})
