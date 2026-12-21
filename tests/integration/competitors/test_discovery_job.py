"""AC-JOB-6: adding a competitor queues discovery instead of waiting for it."""

import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.competitors.dependencies import get_site_discovery
from src.competitors.discovery import SiteDiscovery
from src.competitors.models import Competitor
from src.competitors.repository import CompetitorSourceRepository
from src.competitors.service import CompetitorService
from src.config import settings
from src.exceptions import ServiceError
from src.jobs.exceptions import JobStepFailed
from tests.integration.competitors.conftest import make_discovery
from tests.integration.products.conftest import ensure_product

URL = "/api/v1/competitors"


class NeverRuns(SiteDiscovery):
    """Only the address check is allowed during the request."""

    async def discover(self, base_url: str):
        raise AssertionError("discovery ran inside the request")


class Counting(SiteDiscovery):
    def __init__(self, error: Exception | None = None) -> None:
        super().__init__()
        self.calls = 0
        self.error = error

    async def discover(self, base_url: str):
        self.calls += 1
        if self.error:
            raise self.error
        return [(f"{base_url}/pricing", "website")]


async def add(client: AsyncClient):
    return await client.post(
        URL,
        json={
            "product_id": await ensure_product(client),
            "name": "Grey",
            "main_url": "grey.com",
        },
    )


async def read(client: AsyncClient, competitor_id: str) -> dict:
    return (await client.get(f"{URL}/{competitor_id}")).json()["data"]


async def deliver(competitor_id: str, discovery, session_factory) -> None:
    await CompetitorService(discovery=discovery).run_discovery(
        uuid.UUID(competitor_id), 0, session_factory
    )


async def test_add_competitor_queues_discovery_and_does_not_wait(
    app, auth_client: AsyncClient, job_queue
):
    base = make_discovery()
    discovery = NeverRuns(resolver=base.resolver)
    app.dependency_overrides[get_site_discovery] = lambda: discovery

    response = await add(auth_client)

    assert response.status_code == 201
    competitor_id = response.json()["data"]["id"]
    assert job_queue.messages == [
        (
            "discovery",
            {"competitor_id": competitor_id},
            f"discovery-{competitor_id}",
        )
    ]


async def test_add_competitor_when_the_queue_is_down_marks_discovery_failed(
    auth_client: AsyncClient, job_queue
):
    job_queue.error = ServiceError("The job queue is unavailable")

    response = await add(auth_client)

    assert response.status_code == 201
    assert response.json()["data"]["discovery_status"] == "failed"


async def test_run_discovery_delivered_twice_saves_the_pages_once(
    auth_client: AsyncClient, session_factory
):
    competitor_id = (await add(auth_client)).json()["data"]["id"]
    discovery = Counting()

    await deliver(competitor_id, discovery, session_factory)
    await deliver(competitor_id, discovery, session_factory)

    saved = await read(auth_client, competitor_id)
    assert saved["discovery_status"] == "ready"
    assert [s["url"] for s in saved["sources"]] == ["https://grey.com/pricing"]
    assert discovery.calls == 1


async def test_run_discovery_overlapping_deliveries_save_the_pages_once(
    auth_client: AsyncClient, session_factory
):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    class Overtaken(Counting):
        """A second delivery finishes while the first is still searching."""

        async def discover(self, base_url: str):
            await deliver(competitor_id, Counting(), session_factory)
            return await super().discover(base_url)

    await deliver(competitor_id, Overtaken(), session_factory)

    assert len((await read(auth_client, competitor_id))["sources"]) == 1


async def test_run_discovery_that_keeps_failing_ends_as_failed(
    auth_client: AsyncClient, session_factory
):
    competitor_id = (await add(auth_client)).json()["data"]["id"]
    discovery = Counting(error=RuntimeError("boom"))

    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await deliver(competitor_id, discovery, session_factory)
        saved = await read(auth_client, competitor_id)
        assert saved["discovery_status"] == "discovering"
    await deliver(competitor_id, discovery, session_factory)
    await deliver(competitor_id, discovery, session_factory)

    saved = await read(auth_client, competitor_id)
    assert saved["discovery_status"] == "failed"
    assert saved["sources"] == []
    assert discovery.calls == settings.JOB_STEP_ATTEMPTS


async def test_run_discovery_of_a_site_that_is_down_ends_as_failed_with_no_pages(
    auth_client: AsyncClient, session_factory
):
    """AC-DIS-1."""
    import httpx

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    competitor_id = (await add(auth_client)).json()["data"]["id"]
    discovery = make_discovery(down)

    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await deliver(competitor_id, discovery, session_factory)
    await deliver(competitor_id, discovery, session_factory)

    saved = await read(auth_client, competitor_id)
    assert (saved["discovery_status"], saved["sources"]) == ("failed", [])


async def test_run_discovery_of_a_site_forbidding_robots_ends_as_failed_at_once(
    auth_client: AsyncClient, session_factory
):
    """AC-DIS-10: trying again cannot help, so no attempt is wasted."""
    import httpx

    def closed(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200)

    competitor_id = (await add(auth_client)).json()["data"]["id"]

    await deliver(competitor_id, make_discovery(closed), session_factory)

    saved = await read(auth_client, competitor_id)
    assert (saved["discovery_status"], saved["sources"]) == ("failed", [])
    async with session_factory() as session:
        query = select(Competitor).where(Competitor.uuid == uuid.UUID(competitor_id))
        assert (await session.exec(query)).one().discovery_attempts == 1


async def test_run_discovery_attempts_cut_short_end_as_failed(
    auth_client: AsyncClient, session_factory
):
    """A killed process records nothing, so the count is checked before running."""
    competitor_id = (await add(auth_client)).json()["data"]["id"]
    async with session_factory() as session:
        query = select(Competitor).where(Competitor.uuid == uuid.UUID(competitor_id))
        competitor = (await session.exec(query)).one()
        competitor.discovery_attempts = settings.JOB_STEP_ATTEMPTS
        await session.commit()
    discovery = Counting()

    await deliver(competitor_id, discovery, session_factory)

    assert (await read(auth_client, competitor_id))["discovery_status"] == "failed"
    assert discovery.calls == 0


async def test_run_discovery_failing_midway_saves_nothing_and_can_resume(
    auth_client: AsyncClient, session_factory
):
    """AC-CNV-1: the pages and the ready status are saved together or not at all."""
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    with (
        patch.object(
            CompetitorSourceRepository, "bulk_create", side_effect=RuntimeError("boom")
        ),
        pytest.raises(JobStepFailed),
    ):
        await deliver(competitor_id, Counting(), session_factory)

    saved = await read(auth_client, competitor_id)
    assert (saved["discovery_status"], saved["sources"]) == ("discovering", [])

    await deliver(competitor_id, Counting(), session_factory)
    assert (await read(auth_client, competitor_id))["discovery_status"] == "ready"


async def test_run_discovery_for_a_deleted_competitor_does_nothing(session_factory):
    discovery = Counting()

    await deliver(str(uuid.uuid4()), discovery, session_factory)

    assert discovery.calls == 0
