from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel.ext.asyncio.session import AsyncSession

import src.db.models  # noqa: F401  # registers every table for relationships
from src.config import settings


def connection_settings(
    database_url: str, limit_statements: bool = True
) -> tuple[URL, dict[str, Any]]:
    """
    Adapt a Postgres URL (local or Neon's pooled one) for asyncpg.

    Neon's pooler is PgBouncer in transaction mode: prepared statements must
    not be cached or reuse names. asyncpg also rejects libpq's `sslmode`.

    A database that does not answer fails the caller quickly (R-OPS-8).
    """
    url = make_url(database_url).set(drivername="postgresql+asyncpg")
    connect_args: dict[str, Any] = {
        "timeout": settings.DB_CONNECT_TIMEOUT_SECONDS,
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
    }
    if limit_statements:
        connect_args["command_timeout"] = settings.DB_COMMAND_TIMEOUT_SECONDS
    ssl_mode = url.query.get("sslmode")
    if ssl_mode:
        connect_args["ssl"] = ssl_mode
    return url.difference_update_query(["sslmode", "channel_binding"]), connect_args


def create_engine(
    database_url: str, echo: bool = False, limit_statements: bool = True
) -> AsyncEngine:
    """No application-side pool: the database pooler and serverless host own that."""
    url, connect_args = connection_settings(database_url, limit_statements)
    return create_async_engine(
        url, connect_args=connect_args, poolclass=NullPool, echo=echo
    )


async_engine = create_engine(
    settings.DATABASE_URL, echo=settings.ENVIRONMENT == "local"
)
session_factory = async_sessionmaker(
    bind=async_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        yield session
