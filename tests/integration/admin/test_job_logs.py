"""AC-OPS-1 (R-OPS-1): only admins view job logs, and they can filter them."""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.db.models import Competitor, Job
from src.research.enums import JobStatus, JobType

URL = "/api/v1/admin/logs"


def day(number: int) -> datetime:
    return datetime(2026, 11, number, 12, tzinfo=UTC)


@pytest.fixture
async def jobs(db_session: AsyncSession) -> dict[str, Job]:
    """Three jobs of two users other than the admin, one day apart."""
    saved: dict[str, Job] = {}
    owners = {}
    for name in ("acme", "globex"):
        user = User(first_name=name, last_name="Owner", email=f"{name}@example.com")
        db_session.add(user)
        await db_session.flush()
        competitor = Competitor(
            user_id=user.id, name=name, main_url=f"https://{name}.example"
        )
        db_session.add(competitor)
        await db_session.flush()
        owners[name] = competitor

    for key, owner, status, job_type, created in (
        ("old", "acme", JobStatus.completed, JobType.scheduled, day(1)),
        ("failed", "acme", JobStatus.failed, JobType.on_demand, day(2)),
        ("scan", "globex", JobStatus.failed, JobType.alert_scan, day(3)),
    ):
        job = Job(
            user_id=owners[owner].user_id,
            competitor_id=owners[owner].id,
            status=status,
            job_type=job_type,
            created_at=created,
            started_at=created,
            completed_at=created,
        )
        db_session.add(job)
        saved[key] = job
    await db_session.commit()
    for job in saved.values():
        await db_session.refresh(job)  # loads the public ids of its parents
    return saved


def ids(body: dict) -> list[str]:
    return [item["id"] for item in body["data"]]


async def test_list_job_logs_shows_every_users_jobs_newest_first(
    admin_client: AsyncClient, jobs
):
    response = await admin_client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert ids(body) == [str(jobs[key].uuid) for key in ("scan", "failed", "old")]
    assert body["meta"] == {"total": 3, "limit": 20, "offset": 0}
    first = body["data"][0]
    assert set(first) == {
        "id",
        "user_id",
        "competitor",
        "job_type",
        "status",
        "queue_message_id",
        "started_at",
        "completed_at",
        "created_at",
        "model_calls",
        "input_tokens",
        "output_tokens",
        "cost_usd",
        "unpriced_calls",
        "search_calls",
        "firecrawl_credits",
    }
    assert first["user_id"] == str(jobs["scan"].user_uuid)
    assert first["competitor"]["name"] == "globex"


async def test_list_job_logs_pages_with_total_of_all_matches(
    admin_client: AsyncClient, jobs
):
    body = (await admin_client.get(URL, params={"limit": 1, "offset": 1})).json()

    assert ids(body) == [str(jobs["failed"].uuid)]
    assert body["meta"] == {"total": 3, "limit": 1, "offset": 1}


@pytest.mark.parametrize(
    "params, expected",
    [
        ({"status": "failed"}, ["scan", "failed"]),
        ({"job_type": "scheduled"}, ["old"]),
        ({"date_from": "2026-11-02T12:00:00Z"}, ["scan", "failed"]),
        ({"date_to": "2026-11-02T12:00:00Z"}, ["failed", "old"]),
        # Without a zone, a time is read as UTC.
        ({"date_from": "2026-11-02T12:00:01"}, ["scan"]),
        ({"date_to": "2026-11-02T13:00:00+01:00"}, ["failed", "old"]),
        ({"status": "failed", "job_type": "on_demand"}, ["failed"]),
        ({"status": "pending"}, []),
    ],
)
async def test_list_job_logs_filters(
    admin_client: AsyncClient, jobs, params: dict, expected: list[str]
):
    response = await admin_client.get(URL, params=params)

    assert response.status_code == 200
    body = response.json()
    assert ids(body) == [str(jobs[key].uuid) for key in expected]
    assert body["meta"]["total"] == len(expected)


async def test_list_job_logs_filters_by_competitor(admin_client: AsyncClient, jobs):
    competitor_id = str(jobs["old"].competitor_uuid)

    body = (await admin_client.get(URL, params={"competitor_id": competitor_id})).json()

    assert ids(body) == [str(jobs["failed"].uuid), str(jobs["old"].uuid)]
    assert body["meta"]["total"] == 2


async def test_list_job_logs_unknown_competitor_is_empty(
    admin_client: AsyncClient, jobs
):
    response = await admin_client.get(URL, params={"competitor_id": str(uuid.uuid4())})

    assert response.status_code == 200
    assert response.json()["data"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"status": "broken"},
        {"job_type": "WF1"},
        {"competitor_id": "acme"},
        {"date_from": "yesterday"},
        {"limit": 101},
    ],
)
async def test_list_job_logs_invalid_filter_is_422(
    admin_client: AsyncClient, params: dict
):
    response = await admin_client.get(URL, params=params)

    assert response.status_code == 422
    assert response.json()["err_code"] == "validation_error"


async def test_list_job_logs_without_token_is_401(client: AsyncClient):
    response = await client.get(URL)

    assert response.status_code == 401
    assert response.json()["err_code"] == "unauthorized"


async def test_job_logs_refuse_a_user_token(
    client: AsyncClient, current_user, token_for
):
    """AC-ADM-1"""
    token = await token_for(current_user)

    response = await client.get(URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["err_code"] == "access_token_required"
