"""Spec 011: each plan caps competitors and research runs."""

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlmodel import func, select

from src.audit.models import AdminAuditLog
from src.auth.enums import UserPlan
from src.auth.models import User
from src.competitors.models import Competitor
from src.config import settings
from src.exceptions import ServiceError
from tests.integration.products.conftest import ensure_product

COMPETITORS = "/api/v1/competitors"
TRIGGER = "/api/v1/research/trigger"
USAGE = "/api/v1/profile/usage"


@pytest.fixture(autouse=True)
def public_urls(monkeypatch):
    async def safe(self, url):
        return None

    monkeypatch.setattr("src.competitors.discovery.SiteDiscovery.ensure_safe", safe)


async def add(client: AsyncClient, name: str, product_id: str | None = None):
    return await client.post(
        COMPETITORS,
        json={
            "product_id": product_id or await ensure_product(client),
            "name": name,
            "main_url": f"https://{name}.example",
        },
    )


async def seed(db_session, user, count: int) -> list[uuid.UUID]:
    rows = [
        Competitor(user_id=user.id, name=f"rival{i}", main_url=f"https://r{i}.example")
        for i in range(count)
    ]
    db_session.add_all(rows)
    await db_session.commit()
    return [row.uuid for row in rows]


async def usage(client: AsyncClient) -> dict:
    response = await client.get(USAGE)
    assert response.status_code == 200
    return response.json()["data"]


async def test_free_cap_on_competitors_and_more_when_paid(
    auth_client: AsyncClient, admin_client: AsyncClient, current_user, db_session
):
    for i in range(3):
        assert (await add(auth_client, f"rival{i}")).status_code == 201
    refused = await add(auth_client, "fourth")
    assert refused.status_code == 409
    assert refused.json()["err_code"] == "competitor_limit_reached"

    url = f"/api/v1/admin/users/{current_user.uuid}/plan"
    changed = await admin_client.put(url, json={"plan": "paid"})

    assert changed.json()["data"]["plan"] == "paid"
    assert (await add(auth_client, "fourth")).status_code == 201


async def test_concurrent_additions_take_one_last_place(
    committing_client: AsyncClient, committing_user, committing_session
):
    await seed(committing_session, committing_user, 2)

    product_id = await ensure_product(committing_client)

    responses = await asyncio.gather(
        add(committing_client, "one", product_id),
        add(committing_client, "two", product_id),
    )

    assert sorted(r.status_code for r in responses) == [201, 409]
    total = await committing_session.exec(
        select(func.count())
        .select_from(Competitor)
        .where(Competitor.user_id == committing_user.id)
    )
    assert total.one() == 3


async def test_an_account_over_its_cap_keeps_its_competitors(
    auth_client: AsyncClient, current_user, db_session
):
    await seed(db_session, current_user, 10)

    assert (await add(auth_client, "more")).status_code == 409
    listed = await auth_client.get(COMPETITORS)
    assert listed.json()["meta"]["total"] == 10


@pytest.mark.parametrize(("plan", "sixth"), [("free", 429), ("paid", 202)])
async def test_daily_runs_follow_the_plan(
    auth_client: AsyncClient, current_user, db_session, plan, sixth
):
    current_user.plan = UserPlan(plan)
    db_session.add(current_user)
    await db_session.commit()
    [competitor_id] = await seed(db_session, current_user, 1)
    body = {"competitor_id": str(competitor_id)}
    for _ in range(5):
        assert (await auth_client.post(TRIGGER, json=body)).status_code == 202

    response = await auth_client.post(TRIGGER, json=body)

    assert response.status_code == sixth
    assert (await usage(auth_client))["runs_used"] == (5 if sixth == 429 else 6)


async def test_a_run_that_cannot_be_queued_is_not_counted(
    auth_client: AsyncClient, current_user, db_session, job_queue
):
    [competitor_id] = await seed(db_session, current_user, 1)
    job_queue.error = ServiceError("down")

    response = await auth_client.post(
        TRIGGER, json={"competitor_id": str(competitor_id)}
    )

    assert response.status_code == 500
    assert (await usage(auth_client))["runs_used"] == 0


async def test_usage_matches_what_was_used(
    auth_client: AsyncClient, current_user, db_session
):
    ids = await seed(db_session, current_user, 2)
    before = await usage(auth_client)
    assert before == {
        "plan": "free",
        "competitors_used": 2,
        "competitors_allowed": settings.FREE_COMPETITORS,
        "products_used": 1,  # the one the seeded competitors were put under
        "products_allowed": settings.FREE_PRODUCTS,
        "runs_used": 0,
        "runs_allowed": settings.FREE_RUNS_PER_DAY,
        "runs_remaining": settings.FREE_RUNS_PER_DAY,
        "resets_at": None,
    }

    await auth_client.post(TRIGGER, json={"competitor_id": str(ids[0])})

    after = await usage(auth_client)
    assert (after["runs_used"], after["runs_remaining"]) == (1, 4)
    assert after["resets_at"]


async def test_usage_fails_when_the_count_cannot_be_read(
    auth_client: AsyncClient, monkeypatch
):
    async def down(self, key):
        raise ServiceError("Usage is unavailable")

    monkeypatch.setattr("src.providers.redis_client.RedisClient.counter", down)

    assert (await auth_client.get(USAGE)).status_code == 500


async def test_an_admin_reset_lets_the_user_run_again(
    auth_client: AsyncClient,
    admin_client: AsyncClient,
    current_user,
    db_session,
    redis_client,
):
    [competitor_id] = await seed(db_session, current_user, 1)
    body = {"competitor_id": str(competitor_id)}
    await redis_client.set(f"rate_limit:research:{current_user.uuid}", 5, ex=600)
    assert (await auth_client.post(TRIGGER, json=body)).status_code == 429

    url = f"/api/v1/admin/users/{current_user.uuid}/reset-runs"
    assert (await admin_client.post(url)).status_code == 200

    assert (await auth_client.post(TRIGGER, json=body)).status_code == 202
    rows = (await db_session.exec(select(AdminAuditLog))).all()
    assert [row.action for row in rows] == ["admin.user_runs_reset"]


async def test_plan_change_is_recorded_once(
    admin_client: AsyncClient, current_user, db_session
):
    url = f"/api/v1/admin/users/{current_user.uuid}/plan"

    same = await admin_client.put(url, json={"plan": "free"})
    await admin_client.put(url, json={"plan": "paid"})
    bad = await admin_client.put(url, json={"plan": "gold"})

    assert (same.status_code, bad.status_code) == (409, 422)
    [row] = (await db_session.exec(select(AdminAuditLog))).all()
    assert (row.action, row.changed_fields) == ("admin.user_plan_changed", ["plan"])
    assert (
        await db_session.get(User, current_user.id, populate_existing=True)
    ).plan == ("paid")


@pytest.mark.parametrize(("method", "path"), [("PUT", "plan"), ("POST", "reset-runs")])
async def test_a_user_token_cannot_change_limits(
    client: AsyncClient, current_user, token_for, method, path
):
    headers = {"Authorization": f"Bearer {await token_for(current_user)}"}

    response = await client.request(
        method,
        f"/api/v1/admin/users/{current_user.uuid}/{path}",
        headers=headers,
        json={"plan": "paid"},
    )

    assert response.status_code == 401
