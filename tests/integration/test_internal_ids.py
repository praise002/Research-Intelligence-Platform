"""Spec 012: integer keys stay inside the database; callers only see UUIDs."""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from src.db.models import Alert, Competitor, Job, Report, Schedule

API = "/api/v1"
# The queue's own message id, not one of our keys.
NOT_OURS = {"queue_message_id"}


@pytest.fixture
async def owned(db_session, current_user) -> dict:
    """One of each thing a user and an admin can read back."""
    competitor = Competitor(
        user_id=current_user.id, name="Rival", main_url="https://rival.example"
    )
    db_session.add(competitor)
    await db_session.flush()
    keys = {"user_id": current_user.id, "competitor_id": competitor.id}
    job = Job(**keys, model_calls=1, cost_usd=1)
    db_session.add(job)
    await db_session.flush()
    report = Report(**keys, job_id=job.id, content="r", quality_score=1.0)
    alert = Alert(**keys, job_id=job.id, signal_type="pricing", content="x")
    db_session.add_all([report, alert, Schedule(user_id=current_user.id)])
    await db_session.commit()
    return {
        "competitor": competitor,
        "job": job,
        "report": report,
        "alert": alert,
        "user": current_user,
    }


def public_ids(body, path: str = ""):
    """Every value named like an id, anywhere in a response."""
    if isinstance(body, list):
        for item in body:
            yield from public_ids(item, path)
    elif isinstance(body, dict):
        for key, value in body.items():
            if key in NOT_OURS:
                continue
            if key == "id" or key.endswith(("_id", "_ids")):
                for one in value if isinstance(value, list) else [value]:
                    if one is not None:
                        yield f"{path}.{key}", one
            else:
                yield from public_ids(value, f"{path}.{key}")


def assert_only_uuids(response) -> None:
    assert response.status_code == 200, (response.url, response.text)
    found = list(public_ids(response.json()))
    assert found, response.url
    for name, value in found:
        assert isinstance(value, str) and uuid.UUID(value), (name, value)


async def test_user_responses_hold_only_uuids(auth_client: AsyncClient, owned):
    paths = ["competitors", "research/jobs", "reports", "alerts"]
    paths += [f"competitors/{owned['competitor'].uuid}"]
    paths += [f"research/jobs/{owned['job'].uuid}"]
    paths += [f"reports/{owned['report'].uuid}"]
    paths += [f"alerts/{owned['alert'].uuid}", "profile"]

    for path in paths:
        assert_only_uuids(await auth_client.get(f"{API}/{path}"))


async def test_admin_responses_hold_only_uuids(admin_client: AsyncClient, owned):
    paths = [
        "logs",
        "reports/review",
        "users",
        f"costs/users?month={datetime.now(UTC):%Y-%m}",
    ]
    paths += [f"reports/review/{owned['report'].uuid}"]
    paths += [f"users/{owned['user'].uuid}"]
    # Writes a row, so the audit log below has one to show.
    reset = f"{API}/admin/users/{owned['user'].uuid}/reset-runs"
    assert (await admin_client.post(reset)).status_code == 200

    for path in [*paths, "audit-log"]:
        assert_only_uuids(await admin_client.get(f"{API}/admin/{path}"))


@pytest.mark.parametrize(
    "path",
    ["competitors/{}", "research/jobs/{}", "reports/{}", "alerts/{}"],
)
async def test_an_integer_key_in_a_url_returns_422(
    auth_client: AsyncClient, owned, path: str
):
    name = path.split("/")[-2].rstrip("s")

    response = await auth_client.get(f"{API}/{path.format(owned[name].id)}")

    assert response.status_code == 422


async def test_an_integer_key_in_a_body_or_admin_url_returns_422(
    auth_client: AsyncClient, admin_client: AsyncClient, owned
):
    body = {"competitor_id": owned["competitor"].id}

    triggered = await auth_client.post(f"{API}/research/trigger", json=body)
    read = await admin_client.get(f"{API}/admin/users/{owned['user'].id}")

    assert (triggered.status_code, read.status_code) == (422, 422)


async def test_tokens_and_queued_jobs_carry_uuids(
    client: AsyncClient, current_user, token_for, db_session, job_queue
):
    """So those made before the move to integer keys still work after it."""
    competitor = Competitor(
        user_id=current_user.id, name="Rival", main_url="https://rival.example"
    )
    db_session.add(competitor)
    await db_session.commit()
    token = await token_for(current_user)
    headers = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        f"{API}/research/trigger",
        json={"competitor_id": str(competitor.uuid)},
        headers=headers,
    )

    from src.auth.security import decode_token

    assert response.status_code == 202, response.text
    assert decode_token(token)["user"]["user_id"] == str(current_user.uuid)
    [(_, payload, _)] = job_queue.messages
    assert payload["job_id"] == response.json()["data"]["job_id"]
    assert uuid.UUID(payload["job_id"])
