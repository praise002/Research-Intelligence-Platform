"""Spec 006: schedule settings (R-SCH-1, AC-SCH-1, D36)."""

import asyncio

import pytest
from httpx import AsyncClient
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.db.models import Schedule

URL = "/api/v1/schedule"


async def saved_schedules(user_id, session: AsyncSession) -> list[Schedule]:
    result = await session.exec(select(Schedule).where(Schedule.user_id == user_id))
    return list(result.all())


async def test_get_schedule_never_set_returns_paused_default_without_saving(
    auth_client: AsyncClient, current_user: User, db_session: AsyncSession
):
    response = await auth_client.get(URL)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["data"] == {
        "frequency": "weekly",
        "day_of_week": "Monday",
        "scheduled_time": "08:00:00",
        "timezone": "UTC",
        "status": "paused",
        "alerts_enabled": True,
        "created_at": None,
        "updated_at": None,
    }
    assert await saved_schedules(current_user.id, db_session) == []


async def test_update_schedule_saves_every_setting(
    auth_client: AsyncClient, current_user: User, db_session: AsyncSession
):
    body = {
        "frequency": "weekly",
        "day_of_week": "Friday",
        "scheduled_time": "17:30",
        "timezone": "Africa/Lagos",
        "status": "active",
    }

    response = await auth_client.patch(URL, json=body)

    assert response.status_code == 200
    data = (await auth_client.get(URL)).json()["data"]
    assert data == response.json()["data"]
    assert {key: data[key] for key in body} == body | {"scheduled_time": "17:30:00"}
    assert data["created_at"] and data["updated_at"]
    assert len(await saved_schedules(current_user.id, db_session)) == 1


async def test_update_schedule_first_change_stays_paused(auth_client: AsyncClient):
    response = await auth_client.patch(URL, json={"scheduled_time": "09:00"})

    assert response.json()["data"]["status"] == "paused"


async def test_update_schedule_pause_keeps_other_settings(
    auth_client: AsyncClient, current_user: User, db_session: AsyncSession
):
    await auth_client.patch(URL, json={"day_of_week": "Friday", "status": "active"})

    response = await auth_client.patch(URL, json={"status": "paused"})

    assert response.json()["data"]["status"] == "paused"
    assert response.json()["data"]["day_of_week"] == "Friday"
    assert len(await saved_schedules(current_user.id, db_session)) == 1


async def test_update_schedule_to_daily_clears_weekday(auth_client: AsyncClient):
    await auth_client.patch(URL, json={"day_of_week": "Friday"})

    response = await auth_client.patch(URL, json={"frequency": "daily"})

    assert response.status_code == 200
    assert response.json()["data"]["day_of_week"] is None


async def test_update_schedule_back_to_weekly_uses_monday(auth_client: AsyncClient):
    await auth_client.patch(URL, json={"frequency": "daily"})

    response = await auth_client.patch(URL, json={"frequency": "weekly"})

    assert response.json()["data"]["day_of_week"] == "Monday"


@pytest.mark.parametrize(
    "timezone", ["Mars/Olympus", "", "Europe", "../../etc/passwd", "localtime"]
)
async def test_update_schedule_invalid_timezone_returns_422(
    auth_client: AsyncClient, timezone: str
):
    response = await auth_client.patch(URL, json={"timezone": timezone})

    assert response.status_code == 422
    assert response.json()["err_code"] == "validation_error"
    assert "timezone" in response.json()["errors"]


async def test_update_schedule_weekday_with_daily_returns_422(
    auth_client: AsyncClient, current_user: User, db_session: AsyncSession
):
    response = await auth_client.patch(
        URL, json={"frequency": "daily", "day_of_week": "Friday"}
    )

    assert response.status_code == 422
    assert response.json()["err_code"] == "weekday_not_allowed"
    assert await saved_schedules(current_user.id, db_session) == []


async def test_update_schedule_weekday_on_saved_daily_returns_422(
    auth_client: AsyncClient,
):
    await auth_client.patch(URL, json={"frequency": "daily"})

    response = await auth_client.patch(URL, json={"day_of_week": "Friday"})

    assert response.status_code == 422
    assert response.json()["err_code"] == "weekday_not_allowed"
    assert (await auth_client.get(URL)).json()["data"]["day_of_week"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"day_of_week": "Someday"},
        {"scheduled_time": "25:00"},
        {"scheduled_time": "08:00+01:00"},
        {"scheduled_time": "08:00:30"},
        {"frequency": "monthly"},
        {"status": "deleted"},
        {"frequency": None},
        {"day_of_week": None},
        {"scheduled_time": None},
        {"timezone": None},
        {"status": None},
    ],
)
async def test_update_schedule_invalid_value_returns_422(
    auth_client: AsyncClient, body: dict
):
    response = await auth_client.patch(URL, json=body)

    assert response.status_code == 422


@pytest.mark.parametrize("method", ["get", "patch"])
async def test_schedule_without_token_returns_401(client: AsyncClient, method: str):
    response = await client.request(method, URL, json={})

    assert response.status_code == 401


async def test_schedule_belongs_to_signed_in_user_only(
    auth_client: AsyncClient, db_session: AsyncSession
):
    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.commit()
    db_session.add(Schedule(user_id=other.id, timezone="Europe/London"))
    await db_session.commit()

    await auth_client.patch(URL, json={"timezone": "Africa/Lagos"})

    assert (await auth_client.get(URL)).json()["data"]["timezone"] == "Africa/Lagos"
    [untouched] = await saved_schedules(other.id, db_session)
    await db_session.refresh(untouched)
    assert untouched.timezone == "Europe/London"


async def test_update_schedule_concurrent_first_changes_save_one_row(
    committing_client: AsyncClient,
    committing_user: User,
    committing_session: AsyncSession,
):
    responses = await asyncio.gather(
        committing_client.patch(URL, json={"timezone": "Africa/Lagos"}),
        committing_client.patch(URL, json={"scheduled_time": "10:00"}),
        committing_client.patch(URL, json={"status": "active"}),
    )

    assert [response.status_code for response in responses] == [200, 200, 200]
    [saved] = await saved_schedules(committing_user.id, committing_session)
    assert saved.timezone == "Africa/Lagos"
    assert saved.scheduled_time.hour == 10
    assert saved.status == "active"
