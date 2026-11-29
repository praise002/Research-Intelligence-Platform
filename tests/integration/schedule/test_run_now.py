"""R-SCH-3: run now, and when a saved schedule is next due (D37, D38)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.config import settings
from src.db.models import Competitor, Job, JobCheckpoint, Schedule
from src.exceptions import ServiceError

URL = "/api/v1/schedule"
RUN_NOW = f"{URL}/run-now"


async def add_competitors(session: AsyncSession, user_id, count: int) -> list:
    rows = [
        Competitor(
            user_id=user_id,
            name=f"Rival {uuid.uuid4().hex[:6]}",
            main_url="https://rival.example",
        )
        for _ in range(count)
    ]
    session.add_all(rows)
    await session.commit()
    return [row.id for row in rows]


async def saved_jobs(session: AsyncSession) -> list[Job]:
    query = select(Job).execution_options(populate_existing=True)
    return list((await session.exec(query)).all())


async def saved_schedule(session: AsyncSession) -> Schedule:
    query = select(Schedule).execution_options(populate_existing=True)
    return (await session.exec(query)).one()


async def test_run_now_starts_one_job_per_own_competitor(
    auth_client: AsyncClient, current_user, db_session, job_queue
):
    own = await add_competitors(db_session, current_user.id, 3)
    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.commit()
    await add_competitors(db_session, other.id, 1)

    response = await auth_client.post(RUN_NOW)

    assert response.status_code == 202
    body = response.json()
    assert body["message"] == "Research started for 3 of 3 competitors"
    assert body["data"]["status"] == "pending"
    jobs = await saved_jobs(db_session)
    assert sorted(job.competitor_id for job in jobs) == sorted(own)
    assert {job.job_type for job in jobs} == {"on_demand"}
    assert sorted(body["data"]["job_ids"]) == sorted(str(job.id) for job in jobs)
    # Queued at once, not staggered.
    assert len(job_queue.messages) == 3


async def test_run_now_without_competitors_starts_nothing(
    auth_client: AsyncClient, job_queue
):
    response = await auth_client.post(RUN_NOW)

    assert response.status_code == 202
    assert response.json()["data"]["job_ids"] == []
    assert job_queue.messages == []


async def test_run_now_counts_one_run_per_competitor(
    auth_client: AsyncClient, current_user, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "ON_DEMAND_JOBS_PER_DAY", 4)
    [first, _] = await add_competitors(db_session, current_user.id, 2)
    trigger = {"competitor_id": str(first)}

    assert (await auth_client.post(RUN_NOW)).status_code == 202
    assert (await auth_client.post(RUN_NOW)).status_code == 202

    refused = await auth_client.post("/api/v1/research/trigger", json=trigger)
    assert refused.status_code == 429


async def test_run_now_too_few_runs_left_returns_429_and_uses_none(
    auth_client: AsyncClient, current_user, db_session, job_queue, monkeypatch
):
    monkeypatch.setattr(settings, "ON_DEMAND_JOBS_PER_DAY", 2)
    [first, *_] = await add_competitors(db_session, current_user.id, 3)
    trigger = {"competitor_id": str(first)}

    response = await auth_client.post(RUN_NOW)

    assert response.status_code == 429
    assert response.json()["err_code"] == "rate_limit_exceeded"
    assert await saved_jobs(db_session) == []
    assert job_queue.messages == []
    for expected in (202, 202, 429):
        single = await auth_client.post("/api/v1/research/trigger", json=trigger)
        assert single.status_code == expected


async def test_run_now_queue_down_returns_500_and_fails_the_jobs(
    auth_client: AsyncClient, current_user, db_session, job_queue
):
    await add_competitors(db_session, current_user.id, 2)
    job_queue.error = ServiceError("down")

    response = await auth_client.post(RUN_NOW)

    assert response.status_code == 500
    assert [job.status for job in await saved_jobs(db_session)] == ["failed"] * 2
    assert (await db_session.exec(select(JobCheckpoint))).all() == []


async def test_run_now_queue_fails_midway_reports_the_started_jobs(
    auth_client: AsyncClient, current_user, db_session, job_queue, monkeypatch
):
    await add_competitors(db_session, current_user.id, 3)
    publish = job_queue.publish

    async def fail_after_one(*args, **kwargs) -> None:
        if job_queue.messages:
            raise ServiceError("down")
        await publish(*args, **kwargs)

    monkeypatch.setattr(job_queue, "publish", fail_after_one)

    response = await auth_client.post(RUN_NOW)

    assert response.status_code == 202
    assert response.json()["message"] == "Research started for 1 of 3 competitors"
    [started] = response.json()["data"]["job_ids"]
    statuses = {str(job.id): job.status for job in await saved_jobs(db_session)}
    assert statuses.pop(started) == "pending"
    assert list(statuses.values()) == ["failed", "failed"]


async def test_run_now_without_token_returns_401(client: AsyncClient):
    assert (await client.post(RUN_NOW)).status_code == 401


async def test_update_schedule_activating_sets_the_next_run(
    auth_client: AsyncClient, db_session
):
    before = datetime.now(UTC)

    await auth_client.patch(URL, json={"frequency": "daily", "status": "active"})

    next_run = (await saved_schedule(db_session)).next_run_at
    assert before < next_run <= before + timedelta(days=1, minutes=1)


async def test_update_schedule_pausing_clears_the_next_run(
    auth_client: AsyncClient, db_session
):
    await auth_client.patch(URL, json={"status": "active"})

    await auth_client.patch(URL, json={"status": "paused"})

    assert (await saved_schedule(db_session)).next_run_at is None


async def test_update_schedule_after_todays_run_waits_for_another_day(
    auth_client: AsyncClient, db_session
):
    await auth_client.patch(URL, json={"frequency": "daily", "status": "active"})
    row = await saved_schedule(db_session)
    now = datetime.now(UTC)
    row.last_run_at = now
    db_session.add(row)
    await db_session.commit()

    await auth_client.patch(URL, json={"scheduled_time": "23:59"})

    assert (await saved_schedule(db_session)).next_run_at.date() > now.date()


@pytest.mark.parametrize("body", [{}, {"status": "active"}, {"frequency": "daily"}])
async def test_update_schedule_changing_nothing_keeps_a_run_that_is_due(
    auth_client: AsyncClient, db_session, body: dict
):
    await auth_client.patch(URL, json={"frequency": "daily", "status": "active"})
    row = await saved_schedule(db_session)
    due = datetime.now(UTC) - timedelta(minutes=1)
    row.next_run_at = due
    db_session.add(row)
    await db_session.commit()

    await auth_client.patch(URL, json=body)

    assert (await saved_schedule(db_session)).next_run_at == due


async def test_update_schedule_changing_zone_cannot_bring_a_run_forward(
    auth_client: AsyncClient, db_session
):
    """In some zone the next date always starts within the hour (D37)."""
    await auth_client.patch(URL, json={"frequency": "daily", "status": "active"})
    row = await saved_schedule(db_session)
    ran = datetime.now(UTC)
    row.last_run_at = ran
    db_session.add(row)
    await db_session.commit()

    for offset in range(-12, 13):
        # In these names the sign is reversed: Etc/GMT-1 is one hour ahead.
        body = {"timezone": f"Etc/GMT{offset:+d}", "scheduled_time": "00:05"}
        await auth_client.patch(URL, json=body)
        next_run = (await saved_schedule(db_session)).next_run_at
        assert next_run - ran >= timedelta(hours=20), body
