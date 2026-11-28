from httpx import AsyncClient
from redis import asyncio as aioredis

from src.auth.models import User


async def test_logout_all_removes_every_session(
    auth_client: AsyncClient, current_user: User, redis_client: aioredis.Redis
):
    key = f"user_sessions:{current_user.id}"
    await redis_client.sadd(key, "first-device", "second-device")

    response = await auth_client.post("/api/v1/auth/logout/all")

    assert response.status_code == 200
    assert await redis_client.exists(key) == 0
