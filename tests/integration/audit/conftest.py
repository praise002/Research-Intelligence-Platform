"""`src` is imported inside functions: this file can load before the test settings."""

import pytest
from sqlmodel import col, select

from tests.integration.competitors.conftest import make_discovery


@pytest.fixture(autouse=True)
def offline_discovery(app):
    from src.competitors.dependencies import get_site_discovery

    app.dependency_overrides[get_site_discovery] = lambda: make_discovery()


@pytest.fixture
def session_factory(db_connection):
    from sqlmodel.ext.asyncio.session import AsyncSession

    def factory() -> AsyncSession:
        return AsyncSession(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return factory


@pytest.fixture
def entries(db_session):
    """Rows of one log, oldest first."""

    async def read(admin: bool = False) -> list:
        from src.audit.models import AdminAuditLog, AuditLog

        model = AdminAuditLog if admin else AuditLog
        result = await db_session.exec(select(model).order_by(col(model.created_at)))
        return list(result.all())

    return read
