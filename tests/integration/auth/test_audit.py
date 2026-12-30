"""Spec 009: what signing in and managing a password leaves in the audit log."""

import pytest
from httpx import AsyncClient
from sqlmodel import col, select

from tests.integration.auth.test_password import (
    PASSWORD,
    bearer,
    code_from,
    login,
    no_rate_limit,
    outbox,
    register,
    verify,
)

__all__ = ["code_from", "no_rate_limit", "outbox"]  # fixtures

NEW_PASSWORD = "Velvet-Harbour-Stone-91!"


@pytest.fixture
def rows(db_session):
    async def read() -> list:
        from src.audit.models import AuditLog

        result = await db_session.exec(
            select(AuditLog).order_by(col(AuditLog.created_at))
        )
        return list(result.all())

    return read


async def actions(rows) -> list[str]:
    return [row.action for row in await rows()]


async def test_password_account_journey_is_recorded(
    client: AsyncClient, outbox, code_from, redis_client, rows
):
    """AC-AUD-1 and AC-AUD-3."""
    email = "ada.obi@example.com"
    await register(client, email=email)
    assert await actions(rows) == []
    code = await code_from(email=email)
    tokens = (
        await client.post(
            "/api/v1/auth/verify-email",
            json={"email": email, "otp": code, "password": PASSWORD},
        )
    ).json()["data"]
    assert await actions(rows) == ["auth.registered", "auth.login"]

    await client.post("/api/v1/auth/logout", headers=bearer(tokens["refresh"]))
    tokens = (await login(client, email=email)).json()["data"]
    await client.post("/api/v1/auth/logout/all", headers=bearer(tokens["access"]))

    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    reset_code = await code_from("password_reset", email=email)
    reset_token = (
        await client.post(
            "/api/v1/auth/verify-reset-otp", json={"email": email, "otp": reset_code}
        )
    ).json()["data"]["reset_token"]
    reset = await client.post(
        "/api/v1/auth/reset-password",
        json={
            "reset_token": reset_token,
            "new_password": NEW_PASSWORD,
            "confirm_new_password": NEW_PASSWORD,
        },
    )
    assert reset.status_code == 200, reset.text
    tokens = (await login(client, NEW_PASSWORD, email)).json()["data"]
    changed = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(tokens["access"]),
        json={
            "current_password": NEW_PASSWORD,
            "new_password": PASSWORD,
            "confirm_new_password": PASSWORD,
        },
    )
    assert changed.status_code == 200, changed.text

    entries = await rows()
    assert [row.action for row in entries] == [
        "auth.registered",
        "auth.login",
        "auth.logout",
        "auth.login",
        "auth.sessions_revoked",
        "auth.password_reset_completed",
        "auth.login",
        "auth.password_changed",
    ]
    assert {row.actor_email for row in entries} == {email}
    assert len({row.actor_id for row in entries}) == 1
    assert {(row.target_type, row.target_id) for row in entries} == {
        ("user", entries[0].actor_id)
    }
    assert entries[-1].changed_fields == ["password_hash"]

    stored = " ".join(str(row.model_dump()) for row in entries)
    secrets = [v for v in tokens.values() if isinstance(v, str)]  # not `restored`
    for secret in (PASSWORD, NEW_PASSWORD, str(code), reset_token, *secrets):
        assert secret not in stored
    assert "$2b$" not in stored and "$argon" not in stored


async def test_refused_sign_ins_are_not_recorded(
    client: AsyncClient, outbox, code_from, rows
):
    """AC-AUD-2."""
    await register(client)
    await login(client)  # not verified yet
    await login(client, "Wrong-Password-77!")
    await verify(client, await code_from(), "Wrong-Password-77!")

    assert await actions(rows) == []


async def test_google_sign_in_is_recorded_once_registered(
    db_session, redis_client, rows
):
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    profile = {"sub": "g-1", "email": "gina@example.com", "email_verified": True}
    redis = RedisService(redis_client)

    await AuthService().sign_in_with_google(profile, db_session, redis)
    await AuthService().sign_in_with_google(profile, db_session, redis)

    assert await actions(rows) == ["auth.registered", "auth.login", "auth.login"]


async def test_google_claiming_an_unverified_account_records_registration(
    client: AsyncClient, outbox, db_session, redis_client, rows
):
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    email = "gina@example.com"
    await register(client, email=email)
    profile = {"sub": "g-2", "email": email, "email_verified": True}

    await AuthService().sign_in_with_google(
        profile, db_session, RedisService(redis_client)
    )

    assert await actions(rows) == ["auth.registered", "auth.login"]


async def test_sign_in_that_opens_no_session_is_not_recorded(
    db_session, current_user, redis_client, rows, monkeypatch
):
    from src.auth import sessions
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    async def down(*args):
        raise ConnectionError("redis down")

    monkeypatch.setattr(sessions, "open_session", down)

    with pytest.raises(ConnectionError):
        await AuthService().sign_in(
            current_user, db_session, RedisService(redis_client)
        )

    assert await actions(rows) == []
