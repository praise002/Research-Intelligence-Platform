"""AC-JOB-1 and AC-JOB-2: requesting research, its daily limit and job status."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from redis.exceptions import ConnectionError

from src.auth.models import User
from src.competitors.models import Competitor
from src.config import settings
from src.research.models import Job

TRIGGER = "/api/v1/research/trigger"
JOBS = "/api/v1/research/jobs"


async def trigger(client: AsyncClient, competitor_id: uuid.UUID):
    return await client.post(TRIGGER, json={"competitor_id": str(competitor_id)})


async def make_competitor(session, user_id: uuid.UUID, name: str = "Acme"):
    row = Competitor(user_id=user_id, name=name, main_url="https://acme.example")
    session.add(row)
    await session.commit()
    return row


@pytest.fixture
async def competitor(db_session, current_user):
    return await make_competitor(db_session, current_user.id)


@pytest.fixture
async def other_user(db_session):
    user = User(first_name="Eve", last_name="Ng", email="eve@example.com")
    db_session.add(user)
    await db_session.commit()
    return user


async def job_total(client: AsyncClient) -> int:
    return (await client.get(JOBS)).json()["meta"]["total"]


async def test_trigger_owned_competitor_returns_pending_job(
    auth_client: AsyncClient, competitor
):
    response = await trigger(auth_client, competitor.uuid)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "success"
    assert body["data"]["status"] == "pending"

    job = (await auth_client.get(f"{JOBS}/{body['data']['job_id']}")).json()["data"]
    assert job["competitor_id"] == str(competitor.uuid)
    assert job["job_type"] == "on_demand"
    assert job["status"] == "pending"
    assert job["created_at"]
    assert job["started_at"] is None
    assert job["completed_at"] is None


@pytest.mark.parametrize("owned_by_another", [True, False])
async def test_trigger_competitor_not_owned_returns_404_and_costs_nothing(
    auth_client: AsyncClient,
    db_session,
    redis_client,
    current_user,
    other_user,
    owned_by_another: bool,
):
    competitor_id = uuid.uuid4()
    if owned_by_another:
        competitor_id = (await make_competitor(db_session, other_user.id)).uuid

    response = await trigger(auth_client, competitor_id)

    assert response.status_code == 404
    assert response.json()["err_code"] == "not_found"
    assert await job_total(auth_client) == 0
    assert await redis_client.keys("rate_limit:research:*") == []


async def test_trigger_after_daily_limit_returns_429(
    auth_client: AsyncClient, competitor, redis_client, current_user
):
    for _ in range(settings.FREE_RUNS_PER_DAY):
        assert (await trigger(auth_client, competitor.uuid)).status_code == 202

    response = await trigger(auth_client, competitor.uuid)

    assert response.status_code == 429
    assert response.json() == {
        "status": "failure",
        "message": "You have used all your research runs for today",
        "err_code": "rate_limit_exceeded",
    }
    assert await job_total(auth_client) == settings.FREE_RUNS_PER_DAY
    ttl = await redis_client.ttl(f"rate_limit:research:{current_user.uuid}")
    assert 0 < ttl <= 86_400


async def test_trigger_concurrent_calls_stop_at_daily_limit(
    committing_client: AsyncClient, committing_user, committing_session
):
    competitor = await make_competitor(committing_session, committing_user.id)
    limit = settings.FREE_RUNS_PER_DAY

    responses = await asyncio.gather(
        *(trigger(committing_client, competitor.uuid) for _ in range(limit + 5))
    )

    codes = sorted(r.status_code for r in responses)
    assert codes == [202] * limit + [429] * 5
    assert await job_total(committing_client) == limit


async def test_trigger_when_limit_cannot_be_checked_creates_no_job(
    auth_client: AsyncClient, competitor, redis_client, monkeypatch
):
    def unavailable(*args, **kwargs):
        raise ConnectionError("down")

    with monkeypatch.context() as patch:
        patch.setattr(redis_client, "pipeline", unavailable)
        response = await trigger(auth_client, competitor.uuid)

    assert response.status_code == 500
    assert response.json()["err_code"] == "service_error"
    assert await job_total(auth_client) == 0


async def test_trigger_without_token_returns_401(client: AsyncClient):
    assert (await trigger(client, uuid.uuid4())).status_code == 401


async def test_list_jobs_returns_only_own_newest_first(
    auth_client: AsyncClient, db_session, competitor, current_user, other_user
):
    now = datetime.now(UTC)
    older = Job(
        user_id=current_user.id,
        competitor_id=competitor.id,
        created_at=now - timedelta(hours=1),
    )
    newer = Job(user_id=current_user.id, competitor_id=competitor.id, created_at=now)
    theirs = await make_competitor(db_session, other_user.id)
    hidden = Job(user_id=other_user.id, competitor_id=theirs.id)
    db_session.add_all([older, newer, hidden])
    await db_session.commit()

    response = await auth_client.get(JOBS, params={"limit": 1})

    assert response.status_code == 200
    assert response.json()["meta"] == {"total": 2, "limit": 1, "offset": 0}
    assert [job["id"] for job in response.json()["data"]] == [str(newer.uuid)]
    missing = await auth_client.get(f"{JOBS}/{hidden.uuid}")
    assert missing.status_code == 404
    assert missing.json()["err_code"] == "not_found"
