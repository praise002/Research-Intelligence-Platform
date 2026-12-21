"""
Shared test setup.

Real Postgres and Redis run in containers. Nothing else may be reached: every
secret is replaced with a dummy value and outbound connections are refused.

The environment is set in pytest_configure because `src.config` reads it at
import time, so no `src` module may be imported at the top of this file.
"""

import os
import socket
import subprocess
import sys
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from redis import asyncio as aioredis
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from sqlmodel.ext.asyncio.session import AsyncSession
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}

# Overrides whatever is in .env, so a developer's real keys are never used.
TEST_ENV = {
    "ENVIRONMENT": "test",
    "SECRET_KEY": "test-secret-key",
    "ALLOWED_HOSTS": "testserver,localhost,127.0.0.1",
    "AUTH_RATE_LIMIT_PER_MINUTE": "20",
    "FRONTEND_CALLBACK_URL": "http://frontend.test/callback",
    "FRONTEND_HOST": "http://frontend.test",
    "BACKEND_CORS_ORIGINS": "",
    "SENTRY_DSN": "",
    "ADMIN_ALERT_EMAIL": "",
    "LANGCHAIN_TRACING_V2": "false",
    "LANGCHAIN_API_KEY": "",
    # Background threads can outlive the network guard: nothing they send may
    # leave this machine. Nothing listens on port 9.
    "LANGSMITH_ENDPOINT": "http://127.0.0.1:9",
    "LANGCHAIN_ENDPOINT": "http://127.0.0.1:9",
    "OPENAI_API_KEY": "test",
    "GEMINI_API_KEY": "test",
    "SERPER_API_KEY": "test",
    "FIRECRAWL_API_KEY": "",
    "RESEND_API_KEY": "test",
    "JOB_QUEUE": "celery",
    "CELERY_BROKER_URL": "",
    "JOBS_BASE_URL": "http://testserver",
    "QSTASH_URL": "https://qstash.test",
    "QSTASH_TOKEN": "test-qstash-token",
    "QSTASH_CURRENT_SIGNING_KEY": "test-current-signing-key-of-32-bytes",
    "QSTASH_NEXT_SIGNING_KEY": "test-next-signing-key-of-32-bytes!!",
    "RESEND_FROM_EMAIL": "reports@example.com",
    "JWT_SECRET": "test-jwt-secret-that-is-at-least-32-bytes-long",
    "JWT_ALGORITHM": "HS256",
    "MAIL_USERNAME": "test",
    "MAIL_PASSWORD": "test",
    "MAIL_FROM": "reports@example.com",
    "MAIL_FROM_NAME": "Test",
    "MAIL_SERVER": "localhost",
    "MAIL_PORT": "1025",
    "GOOGLE_CLIENT_ID": "test",
    "GOOGLE_CLIENT_SECRET": "test",
    "GOOGLE_REDIRECT_URI": "http://testserver/api/v1/auth/google/callback",
}

_containers: list = []


def pytest_configure(config: pytest.Config) -> None:
    if "src.config" in sys.modules:
        raise pytest.UsageError(
            "src.config was imported before the test settings were applied. "
            "Import `src` inside fixtures in any conftest.py."
        )
    os.environ.update(TEST_ENV)

    postgres = PostgresContainer("pgvector/pgvector:pg17", driver="asyncpg")
    redis = RedisContainer("redis:7-alpine")
    for container in (postgres, redis):
        container.start()
        _containers.append(container)

    os.environ["DATABASE_URL"] = postgres.get_connection_url()
    os.environ["REDIS_URL"] = (
        f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(6379)}/0"
    )

    # The real migrations build the schema, so a broken migration fails the run.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
    )


def pytest_unconfigure(config: pytest.Config) -> None:
    while _containers:
        _containers.pop().stop()


@pytest.fixture(scope="session", autouse=True)
def competitors_get_a_product():
    """
    A competitor built straight in a test, without a product, is put under its
    user's first product, made on the spot if there is none. The table still
    refuses a competitor with no product, and the route still requires one
    (tests/integration/competitors/test_product_link.py); this only spares the
    many tests that build a row by hand from naming a product they never use.
    """
    from uuid import uuid4

    from sqlalchemy import event, insert, select

    from src.competitors.models import Competitor
    from src.products.models import Product

    def fill(mapper, connection, target) -> None:
        if target.product_id is not None:
            return
        table = Product.__table__
        found = connection.execute(
            select(table.c.id)
            .where(table.c.user_id == target.user_id)
            .order_by(table.c.id)
            .limit(1)
        ).scalar()
        if found is None:
            found = connection.execute(
                insert(table)
                .values(uuid=uuid4(), user_id=target.user_id, name="Test product")
                .returning(table.c.id)
            ).scalar_one()
        target.product_id = found

    event.listen(Competitor, "before_insert", fill)
    yield
    event.remove(Competitor, "before_insert", fill)


@pytest.fixture(autouse=True)
def block_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect

    def guarded_connect(sock: socket.socket, address):
        is_internet = sock.family in (socket.AF_INET, socket.AF_INET6)
        if is_internet and address[0] not in LOOPBACK_HOSTS:
            raise RuntimeError(f"Test tried to reach an external host: {address[0]}")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture
async def db_connection() -> AsyncGenerator[AsyncConnection, None]:
    """
    A connection inside a transaction that is rolled back after the test.
    Commits made by the app only release a savepoint, so nothing persists.
    """
    from src.config import settings

    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        yield connection
        await transaction.rollback()
    await engine.dispose()


def _savepoint_session(connection: AsyncConnection) -> AsyncSession:
    return AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )


@pytest.fixture
async def db_session(
    db_connection: AsyncConnection,
) -> AsyncGenerator[AsyncSession, None]:
    async with _savepoint_session(db_connection) as session:
        yield session


@pytest.fixture
async def redis_client() -> AsyncGenerator[aioredis.Redis, None]:
    from src.config import settings

    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


class RecordingQueue:
    """Keeps published messages, so a test decides when a job runs."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, dict, str]] = []
        self.error: Exception | None = None

    async def publish(self, task: str, payload: dict, dedup_id: str) -> None:
        if self.error:
            raise self.error
        self.messages.append((task, payload, dedup_id))


@pytest.fixture
def job_queue() -> RecordingQueue:
    return RecordingQueue()


@pytest.fixture
def app(
    db_connection: AsyncConnection,
    redis_client: aioredis.Redis,
    job_queue: "RecordingQueue",
):
    from src.auth.redis import RedisService
    from src.db.database import get_session
    from src.jobs.dependencies import get_job_queue
    from src.main import app as fastapi_app

    # A new session per request, so lazy loading fails here as it would live.
    async def override_get_session():
        async with _savepoint_session(db_connection) as session:
            yield session

    fastapi_app.dependency_overrides[get_session] = override_get_session
    # No test publishes to a real queue unless it asks for one.
    fastapi_app.dependency_overrides[get_job_queue] = lambda: job_queue
    # ASGITransport does not run the lifespan that normally sets these.
    fastapi_app.state.redis_client = redis_client
    fastapi_app.state.redis = RedisService(redis_client)

    yield fastapi_app

    fastapi_app.dependency_overrides.clear()


@pytest.fixture
async def client(app) -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as http_client:
        yield http_client


@pytest.fixture
async def current_user(db_session: AsyncSession):
    from src.auth.models import User

    user = User(first_name="Ada", last_name="Obi", email="ada@example.com")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def auth_client(app, client: AsyncClient, current_user) -> AsyncClient:
    """A client that is already signed in as `current_user`."""
    from src.auth.dependencies import get_current_user
    from src.auth.models import User
    from src.db.database import get_session

    user_id = current_user.id

    # Load the user in the request's own session, as the real dependency does.
    async def override_current_user(session: AsyncSession = Depends(get_session)):
        return await session.get(User, user_id)

    app.dependency_overrides[get_current_user] = override_current_user
    return client


@pytest.fixture
async def committing_engine() -> AsyncGenerator[AsyncEngine, None]:
    """For tests whose requests must truly overlap: nothing is rolled back."""
    from src.config import settings

    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def committing_session(
    committing_engine: AsyncEngine,
) -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSession(committing_engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
async def committing_user(committing_engine: AsyncEngine):
    """A saved user, deleted afterwards along with everything that depends on it."""
    from src.auth.models import User

    user = User(
        first_name="Race", last_name="User", email=f"{uuid.uuid4()}@example.com"
    )
    async with AsyncSession(committing_engine, expire_on_commit=False) as session:
        session.add(user)
        await session.commit()
    yield user
    async with AsyncSession(committing_engine) as session:
        await session.delete(await session.get(User, user.id))
        await session.commit()


@pytest.fixture
def committing_client(
    app, client: AsyncClient, committing_engine: AsyncEngine, committing_user
) -> AsyncClient:
    """Signed in, with a real, separate database session for every request."""
    from src.auth.dependencies import get_current_user
    from src.db.database import get_session

    async def real_session():
        async with AsyncSession(committing_engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_session] = real_session
    app.dependency_overrides[get_current_user] = lambda: committing_user
    return client


@pytest.fixture
def token_for(redis_client: aioredis.Redis):
    """An access token backed by a real session, as signing in would give."""
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    async def issue(user) -> str:
        tokens = await AuthService().create_token_pair(user, RedisService(redis_client))
        return tokens["access"]

    return issue


@pytest.fixture
async def admin(db_session: AsyncSession):
    from src.admin.models import AdminUser

    user = AdminUser(
        email="root@example.com",
        name="Root",
        password_hash="unused",
        is_superuser=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def admin_client(app, client: AsyncClient, admin) -> AsyncClient:
    """A client that passes the admin checks as `admin`."""
    from src.admin.dependencies import get_current_admin
    from src.admin.models import AdminUser
    from src.db.database import get_session

    admin_id = admin.id

    async def override(session: AsyncSession = Depends(get_session)):
        return await session.get(AdminUser, admin_id)

    app.dependency_overrides[get_current_admin] = override
    return client
