"""Spec 009: the logs are append-only, expire, and forget erased accounts."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


@pytest.fixture
def add_row(db_session):
    async def add(age_days: int = 0, admin: bool = False, **fields):
        from src.audit.models import AdminAuditLog, AuditLog

        model = AdminAuditLog if admin else AuditLog
        row = model(
            actor_id=uuid.uuid4(),
            actor_email="someone@example.com",
            action="auth.login",
            created_at=datetime.now(UTC) - timedelta(days=age_days),
            **fields,
        )
        db_session.add(row)
        await db_session.commit()
        return row

    return add


@pytest.mark.parametrize("table", ["audit_log", "admin_audit_log"])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE {table} SET action = 'x'",
        "UPDATE {table} SET actor_email = 'other@example.com'",
        "UPDATE {table} SET actor_email = NULL, action = 'x'",
        "DELETE FROM {table}",
        "TRUNCATE {table}",
    ],
)
async def test_database_refuses_to_change_a_row(
    db_session, add_row, table: str, statement: str
):
    """AC-AUD-4."""
    await add_row(admin=table == "admin_audit_log")

    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.exec(text(statement.format(table=table)))


async def test_database_allows_blanking_a_users_email(db_session, add_row, entries):
    await add_row()

    await db_session.exec(text("UPDATE audit_log SET actor_email = NULL"))

    [row] = await entries()
    assert (row.actor_email, row.action) == (None, "auth.login")


async def test_database_keeps_an_admins_identity(db_session, add_row):
    await add_row(admin=True, ip="203.0.113.5", user_agent="browser")

    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.exec(
            text(
                "UPDATE admin_audit_log "
                "SET actor_email = NULL, ip = NULL, user_agent = NULL"
            )
        )


async def test_cleanup_removes_rows_older_than_two_years(
    add_row, entries, session_factory, redis_client
):
    """AC-AUD-5."""
    from src.auth.redis import RedisService
    from src.privacy.retention import RetentionService

    month = 30.44
    for admin in (False, True):
        await add_row(int(25 * month), admin)
        await add_row(int(23 * month), admin)

    await RetentionService().run(session_factory, RedisService(redis_client))

    for admin in (False, True):
        [row] = await entries(admin)
        assert datetime.now(UTC) - row.created_at < timedelta(days=24 * month)


async def test_erasing_an_account_blanks_its_email(
    db_session, current_user, entries, session_factory, redis_client
):
    from src.audit.enums import UserAction
    from src.audit.recorder import record_user_action
    from src.auth.redis import RedisService
    from src.privacy.retention import RetentionService
    from src.privacy.service import AccountService

    user_id, public_id = current_user.id, current_user.uuid
    redis = RedisService(redis_client)
    await record_user_action(db_session, user_id, UserAction.login)
    await AccountService().request_deletion(user_id, redis, db_session)

    later = datetime.now(UTC) + timedelta(days=31)
    await RetentionService().run(session_factory, redis, later)

    rows = await entries()
    assert [(row.action, row.actor_id, row.actor_email) for row in rows] == [
        ("auth.login", public_id, None),
        ("privacy.deletion_requested", public_id, None),
    ]
