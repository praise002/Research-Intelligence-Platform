"""Spec 010: a superuser manages accounts and sees costs."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.audit.models import AdminAuditLog
from src.auth import passwords
from src.auth.models import User
from src.auth.redis import RedisService
from src.db.models import (
    Alert,
    Competitor,
    Job,
    JobCheckpoint,
    MonthlyUsage,
    Report,
    Schedule,
)
from src.research.enums import JobStatus
from src.schedule.enums import ScheduleStatus

URL = "/api/v1/admin/users"
PASSWORD = "Sturdy-passphrase-1"
REASON = {"reason": "abuse of the service"}


@pytest.fixture
async def member(db_session) -> User:
    user = User(
        first_name="Mira",
        last_name="Okon",
        email="mira@example.com",
        password_hash=passwords.hash_password(PASSWORD),
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
def sent(monkeypatch) -> list[tuple]:
    mail: list[tuple] = []
    monkeypatch.setattr(
        "src.admin.users_router.send_email_by_type",
        lambda _tasks, *args, **kwargs: mail.append((*args, kwargs)),
    )
    return mail


@pytest.fixture
def retain(db_connection, redis_client):
    """Runs the daily cleanup as of `days` from now."""
    from sqlmodel.ext.asyncio.session import AsyncSession

    from src.privacy.retention import RetentionService

    def factory() -> AsyncSession:
        return AsyncSession(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    async def run(days: int) -> None:
        await RetentionService().run(
            factory,
            RedisService(redis_client),
            datetime.now(UTC) + timedelta(days=days),
        )

    return run


async def reload(session, model, key):
    return await session.get(model, key, populate_existing=True)


async def audit_actions(session) -> list[str]:
    rows = await session.exec(select(AdminAuditLog).order_by(AdminAuditLog.created_at))
    return [row.action for row in rows.all()]


async def login(client: AsyncClient, password: str = PASSWORD):
    return await client.post(
        "/api/v1/auth/login",
        json={"email": "mira@example.com", "password": password},
    )


async def test_disable_stops_access_and_work(
    admin_client: AsyncClient, admin, member, db_session, redis_client
):
    signed_in = (await login(admin_client)).json()["data"]
    bearer = {"Authorization": f"Bearer {signed_in['access']}"}
    competitor = Competitor(
        user_id=member.id, name="Rival", main_url="https://rival.example"
    )
    db_session.add(competitor)
    await db_session.flush()
    owned = {"user_id": member.id, "competitor_id": competitor.id}
    job = Job(**owned, status=JobStatus.running)
    report = Report(**owned, content="text", email_pending=True)
    alert = Alert(**owned, signal_type="pricing", content="x", email_pending=True)
    schedule = Schedule(
        user_id=member.id,
        status=ScheduleStatus.active,
        next_run_at=datetime.now(UTC),
    )
    db_session.add_all([job, report, alert, schedule])
    await db_session.flush()
    db_session.add(JobCheckpoint(job_id=job.id, step="gather", state={}))
    await db_session.commit()
    ids = job.id, report.id, alert.id, schedule.id, member.uuid

    response = await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "disabled"
    assert data["admin_reason"] == REASON["reason"]
    assert (
        await admin_client.get("/api/v1/profile", headers=bearer)
    ).status_code == 401
    refused = await login(admin_client)
    assert refused.status_code == 403
    job_id, report_id, alert_id, schedule_id, user_id = ids
    assert (await reload(db_session, Job, job_id)).status == JobStatus.cancelled
    assert await reload(db_session, JobCheckpoint, job_id) is None
    assert (await reload(db_session, Report, report_id)).email_pending is False
    assert (await reload(db_session, Alert, alert_id)).email_pending is False
    stopped = await reload(db_session, Schedule, schedule_id)
    assert stopped.status == ScheduleStatus.paused
    assert stopped.next_run_at is None
    assert await audit_actions(db_session) == ["admin.user_disabled"]
    [row] = (await db_session.exec(select(AdminAuditLog))).all()
    assert (row.actor_id, row.target_type, row.target_id) == (
        admin.uuid,
        "user",
        user_id,
    )


async def test_google_sign_in_of_a_disabled_user_is_refused(
    admin_client: AsyncClient, member, db_session, redis_client
):
    from src.auth.exceptions import UserNotActive
    from src.auth.service import AuthService

    member.google_id = "google-mira"
    db_session.add(member)
    await db_session.commit()
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)
    profile = {"email": member.email, "sub": "google-mira", "email_verified": True}
    await db_session.refresh(member)  # the request used its own session

    with pytest.raises(UserNotActive):
        await AuthService().sign_in_with_google(
            profile, db_session, RedisService(redis_client)
        )


async def test_a_disabled_user_cannot_reset_their_password(
    admin_client: AsyncClient, member, db_session, redis_client
):
    redis = RedisService(redis_client)
    code = await redis.create_code("password_reset", member.email)
    token = await redis.create_reset_token(str(member.uuid))
    before = member.password_hash
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)
    auth = "/api/v1/auth"

    asked = await admin_client.post(
        f"{auth}/forgot-password", json={"email": member.email}
    )
    checked = await admin_client.post(
        f"{auth}/verify-reset-otp", json={"email": member.email, "otp": code}
    )
    reset = await admin_client.post(
        f"{auth}/reset-password",
        json={
            "reset_token": token,
            "new_password": "Another-passphrase-2",
            "confirm_new_password": "Another-passphrase-2",
        },
    )

    assert asked.status_code == 200  # the same answer as for any address
    # No code was sent, so the cooldown was not started.
    assert await redis.acquire_code_send(member.email)
    assert (checked.status_code, reset.status_code) == (400, 401)
    assert (await reload(db_session, User, member.id)).password_hash == before


@pytest.mark.parametrize("by_hand", [False, True])
async def test_a_disabled_unverified_account_cannot_be_changed(
    admin_client: AsyncClient, member, db_session, redis_client, by_hand
):
    member.is_email_verified = False
    member.is_active = not by_hand  # by hand: the database edited directly
    db_session.add(member)
    await db_session.commit()
    if not by_hand:
        await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)
        await db_session.refresh(member)  # the request used its own session
    redis = RedisService(redis_client)
    before = member.password_hash
    auth = "/api/v1/auth"

    again = await admin_client.post(
        f"{auth}/register",
        json={
            "first_name": "New",
            "last_name": "Name",
            "email": member.email,
            "password": "Another-passphrase-2",
            "confirm_password": "Another-passphrase-2",
        },
    )
    resent = await admin_client.post(f"{auth}/resend-otp", json={"email": member.email})
    # No code was sent, so the cooldown was not started.
    assert await redis.acquire_code_send(member.email)
    code = await redis.create_code("verify_email", member.email)
    verified = await admin_client.post(
        f"{auth}/verify-email",
        json={"email": member.email, "otp": code, "password": PASSWORD},
    )

    assert (again.status_code, resent.status_code) == (409, 200)
    assert verified.status_code == 403
    user = await reload(db_session, User, member.id)
    assert (user.first_name, user.password_hash) == ("Mira", before)
    assert user.is_email_verified is False


async def test_google_sign_in_changes_nothing_on_a_disabled_account(
    admin_client: AsyncClient, member, db_session, redis_client
):
    from src.auth.exceptions import UserNotActive
    from src.auth.service import AuthService

    member.is_email_verified = False
    db_session.add(member)
    await db_session.commit()
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)
    await db_session.refresh(member)  # the request used its own session
    before = member.password_hash
    profile = {"email": member.email, "sub": "google-mira", "email_verified": True}

    with pytest.raises(UserNotActive):
        await AuthService().sign_in_with_google(
            profile, db_session, RedisService(redis_client)
        )

    user = await reload(db_session, User, member.id)
    assert (user.google_id, user.password_hash) == (None, before)
    assert user.is_email_verified is False


async def test_enable_ends_a_session_left_over(
    admin_client: AsyncClient, member, token_for
):
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)
    # As a sign-in that raced the disable would leave behind.
    headers = {"Authorization": f"Bearer {await token_for(member)}"}

    await admin_client.post(f"{URL}/{member.uuid}/enable")

    response = await admin_client.get("/api/v1/profile", headers=headers)
    assert response.status_code == 401


async def test_enable_lets_the_user_sign_in_again(
    admin_client: AsyncClient, member, db_session
):
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)

    response = await admin_client.post(f"{URL}/{member.uuid}/enable")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "active"
    assert response.json()["data"]["admin_reason"] is None
    assert (await login(admin_client)).status_code == 200


async def test_an_account_disabled_by_hand_can_be_enabled(
    admin_client: AsyncClient, member, db_session
):
    member.is_active = False
    db_session.add(member)
    await db_session.commit()

    listed = await admin_client.get(URL, params={"status": "disabled"})
    enabled = await admin_client.post(f"{URL}/{member.uuid}/enable")

    assert [row["email"] for row in listed.json()["data"]] == [member.email]
    assert enabled.json()["data"]["status"] == "active"


async def test_disabled_and_waiting_is_not_restored_and_is_erased_on_time(
    admin_client: AsyncClient, member, db_session, retain
):
    user_id, public_id = member.id, member.uuid
    await admin_client.request("DELETE", f"{URL}/{public_id}", json=REASON)
    await admin_client.post(f"{URL}/{public_id}/disable", json=REASON)

    assert (await login(admin_client)).status_code == 403
    waiting = await reload(db_session, User, user_id)
    assert waiting.deletion_requested_at is not None
    await retain(31)
    assert await reload(db_session, User, user_id) is None


async def test_enable_keeps_a_waiting_deletion_until_the_owner_signs_in(
    admin_client: AsyncClient, member, db_session
):
    await admin_client.request("DELETE", f"{URL}/{member.uuid}", json=REASON)
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)

    response = await admin_client.post(f"{URL}/{member.uuid}/enable")

    assert response.json()["data"]["status"] == "pending_deletion"
    assert (await reload(db_session, User, member.id)).is_active is False
    assert (await login(admin_client)).status_code == 200


async def test_admin_deletion_is_restored_by_signing_in(
    admin_client: AsyncClient, member, db_session
):
    deleted = await admin_client.request("DELETE", f"{URL}/{member.uuid}", json=REASON)

    assert deleted.status_code == 200
    assert deleted.json()["data"]["status"] == "pending_deletion"
    assert deleted.json()["data"]["erase_after"]
    assert (await login(admin_client)).status_code == 200
    restored = await reload(db_session, User, member.id)
    assert restored.is_active
    assert restored.deletion_requested_at is None
    assert restored.admin_reason is None


async def test_admin_deletion_is_erased_after_the_grace_period(
    admin_client: AsyncClient, member, db_session, retain
):
    user_id, public_id = member.id, member.uuid
    await admin_client.request("DELETE", f"{URL}/{public_id}", json=REASON)

    await retain(31)

    assert await reload(db_session, User, user_id) is None


async def test_cancelled_deletion_is_not_erased(
    admin_client: AsyncClient, member, db_session, retain
):
    user_id, public_id = member.id, member.uuid
    await admin_client.request("DELETE", f"{URL}/{public_id}", json=REASON)

    response = await admin_client.post(f"{URL}/{public_id}/cancel-deletion")

    assert response.json()["data"]["status"] == "active"
    assert response.json()["data"]["admin_reason"] is None
    await retain(31)
    assert (await reload(db_session, User, user_id)).is_active
    assert (await login(admin_client)).status_code == 200


async def test_cancelling_leaves_a_disabled_account_disabled(
    admin_client: AsyncClient, member
):
    await admin_client.request("DELETE", f"{URL}/{member.uuid}", json=REASON)
    await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)

    response = await admin_client.post(f"{URL}/{member.uuid}/cancel-deletion")

    assert response.json()["data"]["status"] == "disabled"
    assert response.json()["data"]["admin_reason"] == REASON["reason"]
    assert (await login(admin_client)).status_code == 403


@pytest.mark.parametrize("disabled", [True, False])
async def test_verifying_an_email_does_not_lift_an_admin_action(
    admin_client: AsyncClient, member, db_session, redis_client, disabled
):
    """Disabled: refused. Deletion requested by an admin: restored, as a sign-in."""
    member.is_email_verified = False
    db_session.add(member)
    await db_session.commit()
    if disabled:
        await admin_client.post(f"{URL}/{member.uuid}/disable", json=REASON)
    else:
        await admin_client.request("DELETE", f"{URL}/{member.uuid}", json=REASON)
    code = await RedisService(redis_client).create_code("verify_email", member.email)

    response = await admin_client.post(
        "/api/v1/auth/verify-email",
        json={"email": member.email, "otp": code, "password": PASSWORD},
    )

    assert response.status_code == (403 if disabled else 200)
    user = await reload(db_session, User, member.id)
    assert user.is_email_verified is not disabled
    assert user.is_active is not disabled


async def test_revoke_sessions_signs_the_user_out(
    admin_client: AsyncClient, member, db_session
):
    access = (await login(admin_client)).json()["data"]["access"]

    response = await admin_client.post(f"{URL}/{member.uuid}/revoke-sessions")

    assert response.status_code == 200
    profile = await admin_client.get(
        "/api/v1/profile", headers={"Authorization": f"Bearer {access}"}
    )
    assert profile.status_code == 401
    assert await audit_actions(db_session) == ["admin.user_sessions_revoked"]


async def test_password_reset_emails_a_code_the_admin_does_not_see(
    admin_client: AsyncClient, member, db_session, sent
):
    response = await admin_client.post(f"{URL}/{member.uuid}/password-reset")

    assert response.status_code == 200
    [(template, email, _name, context)] = sent
    assert (template, email) == ("password_reset", member.email)
    assert str(context["code"]) not in response.text
    assert await audit_actions(db_session) == ["admin.user_password_reset_sent"]

    again = await admin_client.post(f"{URL}/{member.uuid}/password-reset")
    assert again.status_code == 429
    assert await audit_actions(db_session) == ["admin.user_password_reset_sent"]


@pytest.mark.parametrize("field", ["is_email_verified", "is_active"])
async def test_password_reset_is_refused_for_an_unusable_account(
    admin_client: AsyncClient, member, db_session, sent, field
):
    setattr(member, field, False)
    db_session.add(member)
    await db_session.commit()

    response = await admin_client.post(f"{URL}/{member.uuid}/password-reset")

    assert response.status_code == 409
    assert sent == []
    assert await audit_actions(db_session) == []


async def test_repeats_are_refused_and_write_no_row(
    admin_client: AsyncClient, member, db_session
):
    base = f"{URL}/{member.uuid}"
    for path in ("enable", "cancel-deletion"):
        assert (await admin_client.post(f"{base}/{path}")).status_code == 409
    await admin_client.post(f"{base}/disable", json=REASON)
    repeat = await admin_client.post(f"{base}/disable", json=REASON)
    assert repeat.status_code == 409
    assert repeat.json()["err_code"] == "user_state_conflict"
    await admin_client.request("DELETE", base, json=REASON)
    again = await admin_client.request("DELETE", base, json=REASON)
    assert again.status_code == 409
    await admin_client.post(f"{base}/cancel-deletion")
    await admin_client.post(f"{base}/enable")

    assert await audit_actions(db_session) == [
        "admin.user_disabled",
        "admin.user_deletion_requested",
        "admin.user_deletion_cancelled",
        "admin.user_enabled",
    ]


@pytest.mark.parametrize("reason", [None, "", "   ", "x" * 501, "a\x00b"])
async def test_a_reason_is_required(admin_client: AsyncClient, member, reason):
    body = {} if reason is None else {"reason": reason}

    disabled = await admin_client.post(f"{URL}/{member.uuid}/disable", json=body)
    deleted = await admin_client.request("DELETE", f"{URL}/{member.uuid}", json=body)

    assert (disabled.status_code, deleted.status_code) == (422, 422)


async def test_an_unknown_user_is_404(admin_client: AsyncClient):
    base = f"{URL}/{uuid.uuid4()}"

    assert (await admin_client.get(base)).status_code == 404
    for path in ("enable", "revoke-sessions", "password-reset", "cancel-deletion"):
        assert (await admin_client.post(f"{base}/{path}")).status_code == 404
    posted = await admin_client.post(f"{base}/disable", json=REASON)
    deleted = await admin_client.request("DELETE", base, json=REASON)
    assert (posted.status_code, deleted.status_code) == (404, 404)


async def test_list_searches_and_filters(
    admin_client: AsyncClient, member, current_user
):
    await admin_client.request("DELETE", f"{URL}/{current_user.uuid}", json=REASON)

    async def emails(**params) -> list[str]:
        response = await admin_client.get(URL, params=params)
        assert response.status_code == 200
        return sorted(row["email"] for row in response.json()["data"])

    assert await emails() == ["ada@example.com", "mira@example.com"]
    assert await emails(search="MIRA@") == ["mira@example.com"]
    assert await emails(search="a ob") == ["ada@example.com"]
    assert await emails(search="%") == []
    assert await emails(status="active") == ["mira@example.com"]
    assert await emails(status="pending_deletion") == ["ada@example.com"]
    assert await emails(status="disabled") == []
    page = await admin_client.get(URL, params={"limit": 1})
    assert page.json()["meta"] == {"total": 2, "limit": 1, "offset": 0}


async def test_detail_shows_the_account_without_secrets(
    admin_client: AsyncClient, member, db_session
):
    competitor = Competitor(
        user_id=member.id, name="Rival", main_url="https://rival.example"
    )
    db_session.add(competitor)
    await db_session.flush()
    owned = {"user_id": member.id, "competitor_id": competitor.id}
    db_session.add_all(
        [
            Job(**owned, status=JobStatus.completed, cost_usd=0.25),
            Job(**owned, status=JobStatus.failed, cost_usd=0.5),
            Report(**owned, content="Secret report text"),
        ]
    )
    await db_session.commit()

    response = await admin_client.get(f"{URL}/{member.uuid}")

    data = response.json()["data"]
    assert data["sign_in_methods"] == ["password"]
    assert (data["competitors"], data["jobs"], data["reports"]) == (1, 2, 1)
    assert data["model_cost_usd"] == 0.75
    assert data["schedule_status"] is None
    assert "password_hash" not in response.text
    assert member.password_hash not in response.text
    assert "Secret report text" not in response.text


async def test_costs_match_the_stored_usage(
    admin_client: AsyncClient, member, current_user, db_session
):
    db_session.add_all(
        [
            MonthlyUsage(month=date(2026, 11, 1), model_calls=2, cost_usd=1.5),
            MonthlyUsage(month=date(2026, 12, 1), model_calls=7, cost_usd=9.0),
        ]
    )
    for user, cost, created in [
        (member, 2.0, datetime(2026, 12, 1, tzinfo=UTC)),
        (member, 1.0, datetime(2026, 12, 31, 23, 59, tzinfo=UTC)),
        (current_user, 5.0, datetime(2026, 12, 15, tzinfo=UTC)),
        (current_user, 40.0, datetime(2027, 1, 1, tzinfo=UTC)),
    ]:
        competitor = Competitor(
            user_id=user.id,
            name=f"Rival {cost}",
            main_url=f"https://{uuid.uuid4()}.example",
        )
        db_session.add(competitor)
        await db_session.flush()
        db_session.add(
            Job(
                user_id=user.id,
                competitor_id=competitor.id,
                model_calls=1,
                input_tokens=10,
                cost_usd=cost,
                created_at=created,
            )
        )
    await db_session.commit()

    months = await admin_client.get("/api/v1/admin/costs")
    users = await admin_client.get(
        "/api/v1/admin/costs/users", params={"month": "2026-12"}
    )

    assert [(row["month"], row["cost_usd"]) for row in months.json()["data"]] == [
        ("2026-12-01", 9.0),
        ("2026-11-01", 1.5),
    ]
    assert [
        (row["email"], row["cost_usd"], row["model_calls"], row["input_tokens"])
        for row in users.json()["data"]
    ] == [("ada@example.com", 5.0, 1, 10), ("mira@example.com", 3.0, 2, 20)]
    assert users.json()["meta"]["total"] == 2
    assert "still kept" in users.json()["message"]


@pytest.mark.parametrize("month", ["2026-13", "2026", "0000-01", "9999-12"])
async def test_a_bad_month_is_422(admin_client: AsyncClient, month):
    response = await admin_client.get(
        "/api/v1/admin/costs/users", params={"month": month}
    )

    assert response.status_code == 422


ROUTES = [
    ("GET", "/users"),
    ("GET", "/users/{id}"),
    ("POST", "/users/{id}/disable"),
    ("POST", "/users/{id}/enable"),
    ("POST", "/users/{id}/revoke-sessions"),
    ("POST", "/users/{id}/password-reset"),
    ("POST", "/users/{id}/cancel-deletion"),
    ("DELETE", "/users/{id}"),
    ("GET", "/costs"),
    ("GET", "/costs/users?month=2026-12"),
]


@pytest.mark.parametrize(("method", "path"), ROUTES)
async def test_a_user_token_is_refused(
    client: AsyncClient, member, token_for, method, path
):
    headers = {"Authorization": f"Bearer {await token_for(member)}"}
    url = f"/api/v1/admin{path.format(id=member.uuid)}"

    response = await client.request(method, url, headers=headers, json=REASON)

    assert response.status_code == 401
