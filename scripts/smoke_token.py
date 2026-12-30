"""
Create a throwaway user in the configured database and print an access token,
for running scripts/smoke.py against a local app.

    SMOKE_TOKEN=$(python -m scripts.smoke_token) python scripts/smoke.py
"""

import asyncio
import sys
import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.redis import RedisService
from src.auth.service import AuthService
from src.config import settings
from src.db.database import create_engine
from src.db.models import User
from src.providers.redis_client import create_redis


async def main() -> None:
    if settings.ENVIRONMENT == "production":
        sys.exit("Refusing to create a smoke user in production")

    engine = create_engine(settings.DATABASE_URL)
    user = User(
        first_name="Smoke", last_name="Test", email=f"smoke-{uuid.uuid4()}@example.com"
    )
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add(user)
        await session.commit()
    await engine.dispose()

    redis_client = create_redis(settings.REDIS_URL)
    tokens = await AuthService().create_token_pair(user, RedisService(redis_client))
    await redis_client.aclose()
    print(tokens["access"])


if __name__ == "__main__":
    asyncio.run(main())
