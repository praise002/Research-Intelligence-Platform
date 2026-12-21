"""`src` is imported inside functions: this file can load before the test settings."""

import uuid

import httpx
import pytest

PUBLIC_IP = "93.184.216.34"
DNS = {
    "grey.com": [PUBLIC_IP],
    "www.grey.com": [PUBLIC_IP],
    "docs.grey.com": [PUBLIC_IP],
    "raenest.com": [PUBLIC_IP],
    "localhost": ["127.0.0.1"],
    "internal.test": ["10.0.0.5"],
}


def fake_resolver(host: str) -> list[str]:
    if host in DNS:
        return DNS[host]
    if host.replace(".", "").isdigit() or ":" in host:
        return [host]
    raise OSError(f"unknown host {host}")


def not_found(request: httpx.Request) -> httpx.Response:
    return httpx.Response(404)


PAGES = ("/", "/pricing", "/features", "/blog", "/about")


def live_site(request: httpx.Request) -> httpx.Response:
    """
    A site with no sitemap, robots.txt or llms.txt that has the home page and
    the four common paths and nothing else, as a real site does.
    """
    return httpx.Response(200 if request.url.path in PAGES else 404)


def make_discovery(handler=not_found, **kwargs):
    from src.competitors.discovery import SiteDiscovery

    transport = httpx.MockTransport(handler)
    return SiteDiscovery(
        resolver=fake_resolver, transport=transport, async_transport=transport, **kwargs
    )


@pytest.fixture(autouse=True)
def offline_discovery(app):
    """No competitor test reaches the internet; every site is a live one."""
    from src.competitors.dependencies import get_site_discovery

    app.dependency_overrides[get_site_discovery] = lambda: make_discovery(live_site)


@pytest.fixture
def session_factory(db_connection):
    """Sessions inside the test's transaction. Use them one at a time."""
    from sqlmodel.ext.asyncio.session import AsyncSession

    def factory() -> AsyncSession:
        return AsyncSession(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return factory


@pytest.fixture
def run_discovery(app, job_queue, session_factory):
    """Does what a worker does with every queued discovery message."""
    from src.competitors.dependencies import get_site_discovery
    from src.competitors.service import CompetitorService

    async def run() -> None:
        discovery = app.dependency_overrides[get_site_discovery]()
        for _, payload, _ in list(job_queue.messages):
            await CompetitorService(discovery=discovery).run_discovery(
                uuid.UUID(payload["competitor_id"]),
                payload.get("run", 0),
                session_factory,
            )

    return run
