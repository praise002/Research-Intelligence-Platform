"""AC-OPS-6 (R-OPS-7): deleting an account leaves none of its data."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from src.auth.exceptions import UserNotActive
from src.auth.models import User
from src.auth.redis import RedisService
from src.db.base import SQLModel
from src.db.models import Alert, Job, JobCheckpoint, Report, Schedule
from src.research.enums import JobStatus
from src.schedule.enums import ScheduleStatus

URL = "/api/v1/profile"
GRACE = timedelta(days=30)
# Audit rows outlive an account without its email (tests/integration/audit).
NO_USER_DATA = {"monthlyusage", "admin_user", "audit_log", "admin_audit_log"}


@pytest.fixture
async def google_user(db_session, current_user):
    current_user.auth_provider = "google"
    current_user.google_id = "google-1"
    db_session.add(current_user)
    await db_session.commit()
    return current_user


@pytest.fixture
def redis(redis_client) -> RedisService:
    return RedisService(redis_client)


@pytest.fixture
async def signed_in(client: AsyncClient, google_user, token_for) -> AsyncClient:
    """A real access token, so the app's own checks apply to every request."""
    token = await token_for(google_user)
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def clean(redis, session_factory):
    from src.privacy.retention import RetentionService

    async def run(now: datetime) -> None:
        await RetentionService().run(session_factory, redis, now)

    return run


@pytest.fixture
def sign_in(redis, session_factory, google_user):
    from src.auth.service import AuthService

    async def run() -> None:
        profile = {
            "email": google_user.email,
            "sub": "google-1",
            "email_verified": True,
        }
        async with session_factory() as session:
            await AuthService().sign_in_with_google(profile, session, redis)

    return run


async def get(session_factory, model, key):
    async with session_factory() as session:
        return await session.get(model, key)


async def requested_ago(session_factory, user_id, age: timedelta) -> None:
    async with session_factory() as session:
        user = await session.get(User, user_id)
        user.deletion_requested_at = datetime.now(UTC) - age
        session.add(user)
        await session.commit()


async def test_delete_account_disables_it_and_stops_its_work(
    signed_in: AsyncClient, google_user, seed, session_factory, redis, redis_client
):
    mine = await seed(google_user)
    user_id, google_user_uuid = google_user.id, google_user.uuid
    await redis.start_session(f"user:{google_user_uuid}", "sid-1", "jti-1", 600)

    response = await signed_in.delete(URL)

    assert response.status_code == 202
    data = response.json()["data"]
    requested = datetime.fromisoformat(data["deletion_requested_at"])
    assert datetime.fromisoformat(data["erase_after"]) == requested + GRACE
    user = await get(session_factory, User, user_id)
    assert (user.is_active, user.deletion_requested_at) == (False, requested)
    assert not await redis_client.exists(f"sessions:user:{google_user_uuid}")
    schedule = await get(session_factory, Schedule, mine["schedule"].id)
    assert (schedule.status, schedule.next_run_at) == (ScheduleStatus.paused, None)
    waiting = await get(session_factory, Job, mine["waiting"].id)
    assert waiting.status == JobStatus.cancelled
    assert waiting.completed_at is not None
    assert await get(session_factory, JobCheckpoint, waiting.id) is None
    done = await get(session_factory, Job, mine["done"].id)
    assert done.status == JobStatus.completed
    for model, key in ((Report, "report"), (Alert, "alert")):
        row = await get(session_factory, model, mine[key].id)
        assert row.email_pending is False  # kept, but no longer sent


async def test_delete_account_leaves_other_users_alone(
    signed_in: AsyncClient, google_user, other_user, seed, session_factory
):
    theirs = await seed(other_user)

    await signed_in.delete(URL)

    waiting = await get(session_factory, Job, theirs["waiting"].id)
    assert waiting.status == JobStatus.running
    assert (await get(session_factory, Report, theirs["report"].id)).email_pending


async def test_disabled_account_can_do_nothing(signed_in: AsyncClient):
    await signed_in.delete(URL)

    for response in (
        await signed_in.get(URL),
        await signed_in.get(f"{URL}/export"),
        await signed_in.delete(URL),
    ):
        assert response.status_code == 401  # deleting ended the session


async def test_delete_without_token_is_401(client: AsyncClient):
    assert (await client.delete(URL)).status_code == 401


async def test_run_after_thirty_days_leaves_no_data_of_the_user(
    signed_in: AsyncClient,
    google_user,
    seed,
    clean,
    count,
    session_factory,
    redis,
    redis_client,
):
    await seed(google_user)
    google_user_uuid = google_user.uuid
    await signed_in.delete(URL)
    await redis_client.set(f"rate_limit:research:{google_user_uuid}", 1)
    await redis.start_session(f"user:{google_user_uuid}", "late", "late", 600)

    await clean(datetime.now(UTC) + GRACE + timedelta(minutes=1))

    remaining = {
        table: await count(table)
        for table in SQLModel.metadata.tables
        if table not in NO_USER_DATA
    }
    assert remaining == dict.fromkeys(remaining, 0)
    assert await redis_client.keys(f"*{google_user_uuid}*") == []


async def test_run_erases_only_the_account_that_asked(
    signed_in: AsyncClient, google_user, other_user, seed, clean, count, session_factory
):
    await seed(google_user)
    await seed(other_user)
    await signed_in.delete(URL)

    await clean(datetime.now(UTC) + GRACE + timedelta(minutes=1))

    assert await get(session_factory, User, other_user.id) is not None
    for table in ("product", "competitor", "report", "feedback", "alert", "schedule"):
        assert await count(table) == 1


async def test_erase_removes_only_that_users_cached_rows(
    current_user, other_user, seed, count, session_factory
):
    """While the rows are fresh, so that expiry cannot be what removed them."""
    from src.privacy.repository import AccountRepository

    await seed(current_user)
    await seed(other_user)
    repo = AccountRepository()

    async with session_factory() as session:
        await repo.erase(await repo.lock_user(current_user.id, session), session)
        await session.commit()

    assert await count("querycacheentry") == 1
    assert await count("sourceembedding") == 1
    assert await count("jobcheckpoint") == 1


async def test_run_before_thirty_days_erases_nothing(
    signed_in: AsyncClient, google_user, clean, session_factory
):
    user_id = google_user.id
    await signed_in.delete(URL)

    await clean(datetime.now(UTC) + GRACE - timedelta(minutes=1))

    assert await get(session_factory, User, user_id) is not None


async def test_run_never_erases_an_account_disabled_by_other_means(
    google_user, db_session, clean, session_factory
):
    google_user.is_active = False
    db_session.add(google_user)
    await db_session.commit()

    await clean(datetime.now(UTC) + timedelta(days=4000))

    assert await get(session_factory, User, google_user.id) is not None


async def test_sign_in_within_thirty_days_restores_the_account(
    signed_in: AsyncClient,
    google_user,
    seed,
    sign_in,
    clean,
    session_factory,
    token_for,
):
    mine = await seed(google_user)
    user_id = google_user.id
    await signed_in.delete(URL)

    await sign_in()
    await clean(datetime.now(UTC) + timedelta(days=400))

    user = await get(session_factory, User, user_id)
    assert (user.is_active, user.deletion_requested_at) == (True, None)
    schedule = await get(session_factory, Schedule, mine["schedule"].id)
    assert schedule.status == ScheduleStatus.paused  # the user turns it on again
    signed_in.headers["Authorization"] = f"Bearer {await token_for(user)}"
    assert (await signed_in.get(URL)).status_code == 200


async def test_sign_in_after_thirty_days_is_refused(
    signed_in: AsyncClient, google_user, sign_in, session_factory
):
    user_id = google_user.id
    await signed_in.delete(URL)
    await requested_ago(session_factory, user_id, GRACE + timedelta(minutes=1))

    with pytest.raises(UserNotActive):
        await sign_in()

    assert (await get(session_factory, User, user_id)).is_active is False


async def test_sign_in_does_not_restore_an_account_disabled_by_other_means(
    google_user, db_session, sign_in
):
    google_user.is_active = False
    db_session.add(google_user)
    await db_session.commit()

    with pytest.raises(UserNotActive):
        await sign_in()
