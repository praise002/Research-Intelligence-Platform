"""Spec 008: Google and sign-out gaps."""

import asyncio
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User

CALLBACK = "/api/v1/auth/google/callback"
EMAIL = "mary.jane@example.com"


def query(response) -> dict:
    location = urlparse(response.headers["location"])
    return {k: v[0] for k, v in parse_qs(location.query).items()}


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def saved(db_session, **fields) -> User:
    user = User(first_name="Mary", last_name="Jane", email=EMAIL, **fields)
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.mark.parametrize("claim", [False, None, "true"])
async def test_unverified_google_email_is_refused(
    client: AsyncClient, google_signin, google_user: dict, claim, db_session
):
    google_user["email_verified"] = claim

    response = await client.get(CALLBACK)

    assert query(response) == {"error": "google_auth_failed"}
    assert (await db_session.exec(select(User))).first() is None


async def test_a_different_google_id_is_refused(
    client: AsyncClient, google_signin, db_session
):
    await saved(db_session, google_id="someone-else", is_email_verified=True)

    response = await client.get(CALLBACK)

    assert query(response) == {"error": "google_auth_failed"}


async def test_a_verified_password_account_is_not_taken_over(
    client: AsyncClient, google_signin, db_session
):
    await saved(db_session, password_hash="kept", is_email_verified=True)

    response = await client.get(CALLBACK)

    assert query(response) == {"error": "google_auth_failed"}


async def test_an_unverified_password_account_passes_to_the_google_owner(
    client: AsyncClient, google_signin, db_session
):
    user = await saved(db_session, password_hash="squatter")

    response = await client.get(CALLBACK)

    assert "code" in query(response)
    await db_session.refresh(user)
    assert user.password_hash is None
    assert user.google_id == "google-123"
    assert user.is_email_verified


async def test_disabled_account_is_redirected_with_the_error(
    client: AsyncClient, google_signin, db_session
):
    await saved(
        db_session, google_id="google-123", is_email_verified=True, is_active=False
    )

    response = await client.get(CALLBACK)

    assert query(response) == {"error": "forbidden"}


async def test_logout_cancels_the_access_token_at_once(
    client: AsyncClient, current_user, redis_client
):
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    redis = RedisService(redis_client)
    here = await AuthService().create_token_pair(current_user, redis)
    there = await AuthService().create_token_pair(current_user, redis)

    await client.post("/api/v1/auth/logout", headers=bearer(here["refresh"]))

    gone = await client.get("/api/v1/profile", headers=bearer(here["access"]))
    kept = await client.get("/api/v1/profile", headers=bearer(there["access"]))
    assert (gone.status_code, kept.status_code) == (401, 200)


async def test_access_token_survives_a_refresh(client: AsyncClient, tokens: dict):
    await client.post("/api/v1/auth/token/refresh", headers=bearer(tokens["refresh"]))

    response = await client.get("/api/v1/profile", headers=bearer(tokens["access"]))

    assert response.status_code == 200


async def test_concurrent_first_sign_ins_create_one_user(
    committing_engine, redis_client
):
    """AC-IDN-2"""
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    email = "race.signin@example.com"
    profile = {"sub": "google-race", "email": email, "email_verified": True}

    async def sign_in():
        async with AsyncSession(committing_engine, expire_on_commit=False) as session:
            return await AuthService().sign_in_with_google(
                profile, session, RedisService(redis_client)
            )

    try:
        results = await asyncio.gather(*[sign_in() for _ in range(4)])

        assert len({result.user.id for result in results}) == 1
        assert sum(result.is_new for result in results) == 1
    finally:
        async with AsyncSession(committing_engine) as session:
            user = (await session.exec(select(User).where(User.email == email))).one()
            await session.delete(user)
            await session.commit()
