"""Spec 009: what admins do, and the two routes that read the logs."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

AUTH = "/api/v1/admin/auth"
ADMIN_LOG = "/api/v1/admin/audit-log"
USER_LOG = "/api/v1/admin/user-audit-log"
EMAIL = "boss@example.com"
PASSWORD = "Tr4ffic-Lantern-Quiet!"
NEW_PASSWORD = "Velvet-Harbour-Stone-91!"
AGENT = {"User-Agent": "audit-test/1.0"}


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", **AGENT}


@pytest.fixture
def redis(redis_client):
    from src.auth.redis import RedisService

    return RedisService(redis_client)


@pytest.fixture
def service():
    from src.admin.auth_service import AdminAuthService

    return AdminAuthService()


@pytest.fixture
async def boss(service, db_session):
    return await service.create_superuser(EMAIL, "Boss", PASSWORD, db_session)


async def login(client: AsyncClient, password: str = PASSWORD) -> dict:
    response = await client.post(
        f"{AUTH}/login", json={"email": EMAIL, "password": password}, headers=AGENT
    )
    return response.json().get("data") or {}


async def test_admin_sign_in_actions_are_recorded(client: AsyncClient, boss, entries):
    """AC-AUD-1 to 3."""
    await login(client, "Wrong-Password-77!")
    first = await login(client)
    await client.post(f"{AUTH}/logout", headers=bearer(first["refresh"]))
    second = await login(client)
    changed = await client.post(
        f"{AUTH}/change-password",
        headers=bearer(second["access"]),
        json={
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_new_password": NEW_PASSWORD,
        },
    )
    assert changed.status_code == 200, changed.text
    third = changed.json()["data"]
    await client.post(f"{AUTH}/logout-all", headers=bearer(third["access"]))

    rows = await entries(admin=True)
    assert [row.action for row in rows] == [
        "admin.created",
        "admin.login",
        "admin.logout",
        "admin.login",
        "admin.password_changed",
        "admin.sessions_revoked",
    ]
    assert (rows[0].actor_id, rows[0].actor_email, rows[0].ip) == (None, "script", None)
    assert {(row.actor_id, row.actor_email) for row in rows[1:]} == {(boss.uuid, EMAIL)}
    assert {(row.target_type, row.target_id) for row in rows} == {
        ("admin_user", boss.uuid)
    }
    assert {row.user_agent for row in rows[1:]} == {AGENT["User-Agent"]}
    assert all(row.ip for row in rows[1:])
    stored = " ".join(str(row.model_dump()) for row in rows)
    for secret in (PASSWORD, NEW_PASSWORD, boss.password_hash, *third.values()):
        assert secret not in stored


async def test_script_actions_are_recorded(service, boss, db_session, redis, entries):
    await service.reset_password(EMAIL, NEW_PASSWORD, db_session, redis)
    await service.deactivate(EMAIL, db_session, redis, force=True)

    rows = await entries(admin=True)
    assert [(row.action, row.actor_email, row.changed_fields) for row in rows] == [
        ("admin.created", "script", []),
        ("admin.password_reset", "script", ["password_hash"]),
        ("admin.deactivated", "script", ["is_active"]),
    ]
    assert {row.target_id for row in rows} == {boss.uuid}


async def test_refused_deactivation_is_not_recorded(
    service, boss, db_session, redis, entries
):
    from src.admin.exceptions import LastActiveSuperuser

    with pytest.raises(LastActiveSuperuser):
        await service.deactivate(EMAIL, db_session, redis)

    assert [row.action for row in await entries(admin=True)] == ["admin.created"]


async def test_reading_a_report_is_recorded(
    admin_client: AsyncClient, admin, current_user, db_session, entries
):
    from src.db.models import Competitor, Report
    from src.reports.enums import ReportStatus

    competitor = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(competitor)
    await db_session.flush()
    report = Report(
        user_id=current_user.id,
        competitor_id=competitor.id,
        content="Report text",
        quality_score=2.0,
        sources_count=3,
        status=ReportStatus.completed,
    )
    db_session.add(report)
    await db_session.commit()

    read = await admin_client.get(f"/api/v1/admin/reports/review/{report.uuid}")

    assert read.status_code == 200
    assert read.json()["data"]["content"] == "Report text"
    [row] = await entries(admin=True)
    assert (row.action, row.actor_id, row.target_type, row.target_id) == (
        "admin.report_read",
        admin.uuid,
        "report",
        report.uuid,
    )


@pytest.fixture
async def logged(db_session, current_user, admin):
    from src.audit.enums import AdminAction, UserAction
    from src.audit.recorder import record_admin_action, record_user_action

    for action in (UserAction.login, UserAction.logout, UserAction.exported):
        await record_user_action(db_session, current_user.id, action, current_user)
    await record_admin_action(db_session, admin.id, AdminAction.login, target=admin)
    await db_session.commit()


async def test_logs_are_listed_newest_first_and_paged(
    admin_client: AsyncClient, logged
):
    users = (await admin_client.get(USER_LOG, params={"limit": 2})).json()
    admins = (await admin_client.get(ADMIN_LOG)).json()

    assert users["meta"] == {"total": 3, "limit": 2, "offset": 0}
    assert [row["action"] for row in users["data"]] == [
        "privacy.exported",
        "auth.logout",
    ]
    assert "ip" not in users["data"][0]
    assert [row["action"] for row in admins["data"]] == ["admin.login"]


async def test_filters_narrow_the_log(admin_client: AsyncClient, logged, current_user):
    """AC-AUD-6."""

    async def total(**params) -> int:
        response = await admin_client.get(USER_LOG, params=params)
        assert response.status_code == 200, response.text
        return response.json()["meta"]["total"]

    hour = timedelta(hours=1)
    past = (datetime.now(UTC) - hour).isoformat()
    future = (datetime.now(UTC) + hour).isoformat()

    assert await total(actor_id=str(current_user.uuid)) == 3
    assert await total(actor_email=current_user.email.upper()) == 3
    assert await total(actor_email="nobody@example.com") == 0
    assert await total(action=["auth.login", "auth.logout"]) == 2
    assert await total(target_type="user", target_id=str(current_user.uuid)) == 3
    assert await total(target_type="report") == 0
    assert await total(**{"from": past, "to": future}) == 3
    assert await total(**{"from": future}) == 0
    assert await total(to=past) == 0


@pytest.mark.parametrize(
    "params", [{"tenant_id": "x"}, {"action": "nothing"}, {"actor_id": "x"}]
)
async def test_unknown_filter_is_422(admin_client: AsyncClient, params: dict):
    for url in (ADMIN_LOG, USER_LOG):
        assert (await admin_client.get(url, params=params)).status_code == 422


@pytest.mark.parametrize("url", [ADMIN_LOG, USER_LOG])
async def test_user_token_cannot_read_the_logs(
    client: AsyncClient, current_user, token_for, url: str
):
    token = await token_for(current_user)

    response = await client.get(url, headers=bearer(token))

    assert response.status_code == 401


async def test_sign_in_that_opens_no_session_is_not_recorded(
    service, boss, db_session, redis, entries, monkeypatch
):
    from src.auth import sessions

    async def down(*args):
        raise ConnectionError("redis down")

    monkeypatch.setattr(sessions, "open_session", down)

    with pytest.raises(ConnectionError):
        await service.login(EMAIL, PASSWORD, db_session, redis)

    assert [row.action for row in await entries(admin=True)] == ["admin.created"]
