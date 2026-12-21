"""`src` is imported inside functions: this file can load before the test settings."""

import pytest
from sqlmodel import col, select

PUBLIC_IP = "93.184.216.34"
DNS = {
    "usesupportiq.com": [PUBLIC_IP],
    "www.usesupportiq.com": [PUBLIC_IP],
    "localhost": ["127.0.0.1"],
    "internal.test": ["10.0.0.5"],
}


def fake_resolver(host: str) -> list[str]:
    if host in DNS:
        return DNS[host]
    if host.replace(".", "").isdigit() or ":" in host:
        return [host]
    raise OSError(f"unknown host {host}")


@pytest.fixture(autouse=True)
def offline_resolver(app):
    from src.products.dependencies import get_product_service
    from src.products.service import ProductService

    app.dependency_overrides[get_product_service] = lambda: ProductService(
        resolver=fake_resolver
    )


@pytest.fixture
def entries(db_session):
    """Rows of the user audit log, oldest first."""

    async def read() -> list:
        from src.audit.models import AuditLog

        result = await db_session.exec(
            select(AuditLog).order_by(col(AuditLog.created_at))
        )
        return list(result.all())

    return read
