"""Spec 008: admin accounts and their sign-in."""

import pytest
from httpx import AsyncClient

AUTH = "/api/v1/admin/auth"
LOGS = "/api/v1/admin/logs"
EMAIL = "boss@example.com"
PASSWORD = "Tr4ffic-Lantern-Quiet!"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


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


async def login(client: AsyncClient, password: str = PASSWORD):
    return await client.post(
        f"{AUTH}/login", json={"email": EMAIL, "password": password}
    )


@pytest.fixture
async def tokens(client: AsyncClient, boss) -> dict:
    return (await login(client)).json()["data"]


async def test_admin_signs_in_and_reads_logs(client: AsyncClient, tokens: dict):
    response = await client.get(LOGS, headers=bearer(tokens["access"]))

    assert response.status_code == 200


async def test_admin_token_is_not_a_user_token(client: AsyncClient, tokens: dict):
    profile = await client.get("/api/v1/profile", headers=bearer(tokens["access"]))
    refresh = await client.post(
        "/api/v1/auth/token/refresh", headers=bearer(tokens["refresh"])
    )

    assert (profile.status_code, refresh.status_code) == (401, 401)


async def test_user_token_cannot_refresh_as_admin(
    client: AsyncClient, current_user, redis
):
    from src.auth.service import AuthService

    user = await AuthService().create_token_pair(current_user, redis)

    response = await client.post(f"{AUTH}/refresh", headers=bearer(user["refresh"]))

    assert response.status_code == 401


async def test_user_password_login_does_not_open_admin(
    client: AsyncClient, current_user, db_session
):
    from src.auth.security import hash_password

    current_user.password_hash = hash_password(PASSWORD)
    current_user.is_email_verified = True
    db_session.add(current_user)
    await db_session.commit()

    response = await client.post(
        f"{AUTH}/login", json={"email": current_user.email, "password": PASSWORD}
    )

    assert response.status_code == 401


async def test_admin_who_is_not_superuser_gets_403(
    client: AsyncClient, tokens: dict, boss, db_session
):
    boss.is_superuser = False
    db_session.add(boss)
    await db_session.commit()

    response = await client.get(LOGS, headers=bearer(tokens["access"]))

    assert response.status_code == 403


async def test_refresh_rotates_and_logout_cancels(client: AsyncClient, tokens: dict):
    old = bearer(tokens["refresh"])
    new = (await client.post(f"{AUTH}/refresh", headers=old)).json()["data"]
    reused = await client.post(f"{AUTH}/refresh", headers=old)
    await client.post(f"{AUTH}/logout", headers=bearer(new["refresh"]))
    after = await client.get(LOGS, headers=bearer(new["access"]))

    assert (reused.status_code, after.status_code) == (401, 401)


async def test_logout_all_cancels_every_session(client: AsyncClient, tokens: dict):
    other = (await login(client)).json()["data"]

    await client.post(f"{AUTH}/logout-all", headers=bearer(tokens["access"]))

    response = await client.get(LOGS, headers=bearer(other["access"]))
    assert response.status_code == 401


async def test_change_password(client: AsyncClient, tokens: dict):
    new = "Gl4cier-Pepper-Orbit?"

    response = await client.post(
        f"{AUTH}/change-password",
        json={
            "current_password": PASSWORD,
            "new_password": new,
            "confirm_new_password": new,
        },
        headers=bearer(tokens["access"]),
    )

    assert response.status_code == 200
    assert (await login(client, new)).status_code == 200
    old = await client.get(LOGS, headers=bearer(tokens["access"]))
    assert old.status_code == 401


async def test_login_is_limited_to_five_a_minute(client: AsyncClient, boss):
    for _ in range(5):
        await login(client, "wrong")

    assert (await login(client)).status_code == 429


async def test_deactivated_admin_is_refused_on_the_next_request(
    client: AsyncClient, tokens: dict, service, db_session, redis
):
    await service.deactivate(EMAIL, db_session, redis, force=True)

    response = await client.get(LOGS, headers=bearer(tokens["access"]))

    assert response.status_code == 401
    assert (await login(client)).status_code == 403


async def test_last_superuser_is_kept_unless_forced(boss, service, db_session, redis):
    from src.admin.exceptions import LastActiveSuperuser

    with pytest.raises(LastActiveSuperuser):
        await service.deactivate(EMAIL, db_session, redis)


async def test_one_of_two_superusers_can_be_deactivated(
    boss, service, db_session, redis
):
    await service.create_superuser("two@example.com", "Two", PASSWORD, db_session)

    await service.deactivate(EMAIL, db_session, redis)


async def test_duplicate_admin_email_is_refused(boss, service, db_session):
    from src.admin.exceptions import AdminEmailTaken

    with pytest.raises(AdminEmailTaken):
        await service.create_superuser(EMAIL.upper(), "Again", PASSWORD, db_session)


async def test_reset_password_ends_sessions(
    client: AsyncClient, tokens: dict, service, db_session, redis
):
    await service.reset_password(EMAIL, "Gl4cier-Pepper-Orbit?", db_session, redis)

    response = await client.get(LOGS, headers=bearer(tokens["access"]))

    assert response.status_code == 401
