"""Spec 018: alerts can be switched off while scheduled reports go on."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import col, select

from src.db.models import Competitor, Job, Report, Schedule
from src.exceptions import ServiceError
from src.research.scheduled import ScheduledResearchService

URL = "/api/v1/schedule"
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=30)
DAY = timedelta(days=1)


@pytest.fixture
async def competitor(db_session, current_user):
    """With a report and an active daily schedule that is not due yet."""
    row = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(row)
    await db_session.flush()
    db_session.add(
        Report(
            user_id=current_user.id,
            competitor_id=row.id,
            content="Report: the team plan costs $10.",
            created_at=NOW - DAY,
        )
    )
    db_session.add(
        Schedule(
            user_id=current_user.id,
            frequency="daily",
            day_of_week=None,
            status="active",
            next_run_at=NOW + 365 * DAY,
        )
    )
    await db_session.commit()
    return row


@pytest.fixture
def dispatch(job_queue, session_factory):
    async def run(now: datetime = NOW) -> None:
        await ScheduledResearchService().dispatch(job_queue, session_factory, now)

    return run


async def jobs(session_factory, job_type: str | None = None) -> list[Job]:
    async with session_factory() as session:
        query = select(Job).order_by(col(Job.id))
        if job_type:
            query = query.where(Job.job_type == job_type)
        return list((await session.exec(query)).all())


async def set_due(db_session, now: datetime = NOW) -> None:
    [schedule] = (await db_session.exec(select(Schedule))).all()
    schedule.next_run_at = now
    db_session.add(schedule)
    await db_session.commit()


async def test_get_schedule_alerts_are_on_by_default(auth_client: AsyncClient):
    default = (await auth_client.get(URL)).json()["data"]
    saved = (await auth_client.patch(URL, json={"status": "active"})).json()["data"]

    assert default["alerts_enabled"] is True
    assert saved["alerts_enabled"] is True


async def test_update_schedule_switches_alerts_off_and_on(auth_client: AsyncClient):
    off = await auth_client.patch(URL, json={"alerts_enabled": False})
    read = await auth_client.get(URL)
    on = await auth_client.patch(URL, json={"alerts_enabled": True})

    assert off.json()["data"]["alerts_enabled"] is False
    assert read.json()["data"]["alerts_enabled"] is False
    assert on.json()["data"]["alerts_enabled"] is True


async def test_update_schedule_null_alerts_enabled_is_422(auth_client: AsyncClient):
    response = await auth_client.patch(URL, json={"alerts_enabled": None})

    assert response.status_code == 422


async def test_dispatch_scans_only_while_alerts_are_on(
    competitor, db_session, dispatch, session_factory
):
    await dispatch(NOW)
    scans_on = await jobs(session_factory, "alert_scan")

    [schedule] = (await db_session.exec(select(Schedule))).all()
    schedule.alerts_enabled = False
    db_session.add(schedule)
    await db_session.commit()
    await dispatch(NOW + 2 * DAY)

    assert len(scans_on) == 1
    assert len(await jobs(session_factory, "alert_scan")) == 1


async def test_dispatch_keeps_scheduled_research_with_alerts_off(
    auth_client: AsyncClient, competitor, db_session, dispatch, session_factory
):
    await auth_client.patch(URL, json={"alerts_enabled": False})
    await set_due(db_session)

    await dispatch(NOW)

    assert len(await jobs(session_factory, "scheduled")) == 1
    assert await jobs(session_factory, "alert_scan") == []


async def test_alerts_off_cancels_waiting_scans_only(
    auth_client: AsyncClient,
    competitor,
    db_session,
    dispatch,
    job_queue,
    session_factory,
):
    job_queue.error = ServiceError("queue down")  # jobs stay waiting
    await set_due(db_session)
    await dispatch(NOW)
    job_queue.error = None
    on_demand = await auth_client.post(f"{URL}/run-now")
    assert on_demand.status_code == 202

    response = await auth_client.patch(URL, json={"alerts_enabled": False})
    await dispatch(LATER)

    assert response.status_code == 200
    by_type = {job.job_type: job.status for job in await jobs(session_factory)}
    assert by_type["alert_scan"] == "cancelled"
    assert by_type["scheduled"] == "pending"
    assert by_type["on_demand"] == "pending"


async def test_alerts_off_leaves_a_scan_already_queued_running(
    auth_client: AsyncClient, competitor, dispatch, job_queue, session_factory
):
    await dispatch(NOW)
    queued = len(job_queue.messages)

    await auth_client.patch(URL, json={"alerts_enabled": False})

    [scan] = await jobs(session_factory, "alert_scan")
    assert queued == 1
    assert scan.status == "pending"


async def test_alerts_back_on_starts_a_scan_again(
    auth_client: AsyncClient,
    competitor,
    dispatch,
    job_queue,
    session_factory,
):
    job_queue.error = ServiceError("queue down")
    await dispatch(NOW)
    job_queue.error = None
    await auth_client.patch(URL, json={"alerts_enabled": False})
    await dispatch(LATER)
    assert [j.status for j in await jobs(session_factory, "alert_scan")] == [
        "cancelled"
    ]

    await auth_client.patch(URL, json={"alerts_enabled": True})
    await dispatch(LATER + timedelta(minutes=5))

    statuses = [j.status for j in await jobs(session_factory, "alert_scan")]
    assert statuses == ["cancelled", "pending"]


async def test_pause_and_resume_keep_the_alerts_setting(auth_client: AsyncClient):
    await auth_client.patch(URL, json={"alerts_enabled": False})

    await auth_client.patch(URL, json={"status": "paused"})
    resumed = await auth_client.patch(URL, json={"status": "active"})

    assert resumed.json()["data"]["alerts_enabled"] is False


async def test_same_alerts_setting_does_not_skip_a_run_that_is_due(
    auth_client: AsyncClient, competitor, db_session, dispatch, session_factory
):
    await auth_client.patch(URL, json={"alerts_enabled": False})
    await set_due(db_session)

    await auth_client.patch(URL, json={"alerts_enabled": False})
    await dispatch(NOW)

    assert len(await jobs(session_factory, "scheduled")) == 1
