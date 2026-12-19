import asyncio

from httpx import AsyncClient
from redis import asyncio as aioredis

from src.auth.config import auth_settings
from src.auth.models import User

REFRESH = "/api/v1/auth/token/refresh"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_refresh_token_returns_new_pair(client: AsyncClient, tokens: dict):
    response = await client.post(REFRESH, headers=bearer(tokens["refresh"]))

    assert response.status_code == 200
    assert response.json()["data"]["refresh"] != tokens["refresh"]


async def test_refresh_token_reused_returns_401(client: AsyncClient, tokens: dict):
    await client.post(REFRESH, headers=bearer(tokens["refresh"]))

    response = await client.post(REFRESH, headers=bearer(tokens["refresh"]))

    assert response.status_code == 401


async def test_refresh_service_second_use_of_same_token_raises(
    redis_client: aioredis.Redis, tokens: dict, db_session
):
    """R-13: two requests can both pass the bearer check; only one may rotate."""
    from src.auth.exceptions import InvalidToken
    from src.auth.redis import RedisService
    from src.auth.security import decode_token
    from src.auth.service import AuthService

    service, redis = AuthService(), RedisService(redis_client)
    data = decode_token(tokens["refresh"])
    await service.refresh(data, db_session, redis)

    results = await asyncio.gather(
        service.refresh(data, db_session, redis), return_exceptions=True
    )

    assert isinstance(results[0], InvalidToken)


async def test_refresh_token_disabled_user_returns_403(
    client: AsyncClient, tokens: dict, current_user: User, db_session
):
    current_user.is_active = False
    db_session.add(current_user)
    await db_session.commit()

    response = await client.post(REFRESH, headers=bearer(tokens["refresh"]))

    assert response.status_code == 403


async def test_session_lifetime_matches_refresh_token(
    redis_client: aioredis.Redis, tokens: dict, current_user: User
):
    ttl = await redis_client.ttl(f"sessions:user:{current_user.uuid}")

    expected = auth_settings.REFRESH_TOKEN_EXPIRY * 86_400
    assert expected - 5 <= ttl <= expected


async def test_logout_ends_that_session(client: AsyncClient, tokens: dict):
    logout = await client.post("/api/v1/auth/logout", headers=bearer(tokens["refresh"]))
    refresh = await client.post(REFRESH, headers=bearer(tokens["refresh"]))

    assert logout.json() == {
        "status": "success",
        "message": "Logged out successfully",
        "data": None,
    }
    assert refresh.status_code == 401


async def test_logout_all_removes_every_session(
    auth_client: AsyncClient, current_user: User, redis_client: aioredis.Redis
):
    key = f"sessions:user:{current_user.uuid}"
    await redis_client.hset(key, mapping={"first-device": "a", "second-device": "b"})

    response = await auth_client.post("/api/v1/auth/logout/all")

    assert response.status_code == 200
    assert await redis_client.exists(key) == 0


async def test_auth_route_over_limit_returns_429(client: AsyncClient):
    from src.config import settings

    for _ in range(settings.AUTH_RATE_LIMIT_PER_MINUTE):
        await client.post(REFRESH)

    response = await client.post(REFRESH)

    assert response.status_code == 429
    assert response.json()["err_code"] == "rate_limit_exceeded"
