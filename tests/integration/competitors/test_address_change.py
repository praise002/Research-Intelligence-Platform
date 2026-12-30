"""Spec 013.3: changing a competitor's website drops what was read from the old one."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.alerts.models import ScanSource
from src.competitors.dependencies import get_site_discovery
from src.competitors.discovery import SiteDiscovery
from src.competitors.models import Competitor
from src.competitors.repository import CompetitorRepository
from src.competitors.service import CompetitorService
from src.exceptions import ServiceError
from src.reports.models import Report
from src.research.models import Job
from src.research.repository import JobRepository
from src.schedule.models import Schedule
from tests.integration.competitors.conftest import live_site, make_discovery
from tests.integration.products.conftest import ensure_product

URL = "/api/v1/competitors"


async def add_ready(app, client, job_queue, session_factory) -> str:
    """A competitor at grey.com with its five pages saved."""
    app.dependency_overrides[get_site_discovery] = lambda: make_discovery(live_site)
    response = await client.post(
        URL,
        json={
            "product_id": await ensure_product(client),
            "name": "Grey",
            "main_url": "grey.com",
        },
    )
    competitor_id = response.json()["data"]["id"]
    await deliver(app, job_queue, session_factory)
    job_queue.messages.clear()
    saved = (await client.get(f"{URL}/{competitor_id}")).json()["data"]
    assert (saved["discovery_status"], len(saved["sources"])) == ("ready", 5)
    return competitor_id


async def deliver(app, job_queue, session_factory) -> None:
    discovery = app.dependency_overrides[get_site_discovery]()
    for _, payload, _ in list(job_queue.messages):
        await CompetitorService(discovery=discovery).run_discovery(
            uuid.UUID(payload["competitor_id"]),
            payload.get("run", 0),
            session_factory,
        )


async def change(client: AsyncClient, competitor_id: str, **fields):
    return await client.patch(f"{URL}/{competitor_id}", json=fields)


async def test_change_of_website_drops_the_old_pages_before_answering(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    """AC-DIS-7."""
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)

    response = await change(auth_client, competitor_id, main_url="raenest.com")

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["main_url"] == "https://raenest.com"
    assert (body["discovery_status"], body["sources"]) == ("pending", [])
    assert job_queue.messages == [
        (
            "discovery",
            {"competitor_id": competitor_id, "run": 1},
            f"discovery-{competitor_id}-1",
        )
    ]
    # What research reads is empty too.
    async with session_factory() as session:
        loaded = await CompetitorRepository().list_all_with_sources(
            (await session.exec(select(Competitor))).first().user_id, session
        )
    assert [c.competitor_sources for c in loaded] == [[]]


async def test_research_asked_for_after_a_change_of_website_starts_from_no_old_pages(
    app, auth_client: AsyncClient, job_queue, session_factory, db_session
):
    """AC-DIS-7: research reads the saved pages, and none is left."""
    from src.agent.clients import ResearchClients
    from src.agent.fakes import FakeDeduplicator, FakeExtractor, FakeLLM, FakeSearch
    from src.research.service import ResearchService

    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)
    research = ResearchClients(
        llm=FakeLLM(),
        search=FakeSearch(),
        extractor=FakeExtractor(),
        deduplicator=FakeDeduplicator(),
    )
    db_session.expunge_all()
    before = await ResearchService().research(
        uuid.UUID(competitor_id), research, db_session
    )
    assert before.state["saved_pages"]

    await change(auth_client, competitor_id, main_url="raenest.com")
    db_session.expunge_all()
    after = await ResearchService().research(
        uuid.UUID(competitor_id), research, db_session
    )

    assert after.state["competitor_url"] == "https://raenest.com"
    assert after.state["saved_pages"] == []


async def test_change_of_website_finds_the_new_pages(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)
    await change(auth_client, competitor_id, main_url="raenest.com")

    await deliver(app, job_queue, session_factory)

    saved = (await auth_client.get(f"{URL}/{competitor_id}")).json()["data"]
    assert saved["discovery_status"] == "ready"
    assert {s["url"].split("/")[2] for s in saved["sources"]} == {"raenest.com"}


@pytest.mark.parametrize(
    "new_url",
    ["https://www.grey.com", "http://grey.com", "https://GREY.com/en", "www.grey.com"],
)
async def test_change_that_keeps_the_website_keeps_the_pages(
    app, auth_client: AsyncClient, job_queue, session_factory, new_url: str
):
    """R-DIS-9."""
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)

    response = await change(auth_client, competitor_id, main_url=new_url)

    body = response.json()["data"]
    assert (body["discovery_status"], len(body["sources"])) == ("ready", 5)
    assert job_queue.messages == []


async def test_change_of_name_keeps_the_pages(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)

    body = (await change(auth_client, competitor_id, name="Grey Ltd")).json()["data"]

    assert (body["discovery_status"], len(body["sources"])) == ("ready", 5)
    assert job_queue.messages == []


async def test_change_of_website_while_the_queue_is_down_marks_discovery_failed(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)
    job_queue.error = ServiceError("The job queue is unavailable")

    body = (await change(auth_client, competitor_id, main_url="raenest.com")).json()[
        "data"
    ]

    assert (body["discovery_status"], body["sources"]) == ("failed", [])


async def test_change_of_website_to_a_private_address_is_refused_and_keeps_the_pages(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)

    response = await change(auth_client, competitor_id, main_url="internal.test")

    assert response.status_code == 422
    saved = (await auth_client.get(f"{URL}/{competitor_id}")).json()["data"]
    assert len(saved["sources"]) == 5
    assert job_queue.messages == []


async def test_search_of_the_old_address_that_ends_after_the_change_saves_nothing(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    """AC-DIS-8: the search started before the edit finishes after it."""
    app.dependency_overrides[get_site_discovery] = lambda: make_discovery(live_site)
    response = await auth_client.post(
        URL,
        json={
            "product_id": await ensure_product(auth_client),
            "name": "Grey",
            "main_url": "grey.com",
        },
    )
    competitor_id = response.json()["data"]["id"]

    class Overtaken(SiteDiscovery):
        """The user edits the address while the search is still running."""

        async def discover(self, base_url: str):
            await change(auth_client, competitor_id, main_url="raenest.com")
            return await super().discover(base_url)

    site = httpx.MockTransport(live_site)
    old_search = Overtaken(
        resolver=make_discovery().resolver, transport=site, async_transport=site
    )
    await CompetitorService(discovery=old_search).run_discovery(
        uuid.UUID(competitor_id), 0, session_factory
    )

    saved = (await auth_client.get(f"{URL}/{competitor_id}")).json()["data"]
    assert (saved["main_url"], saved["discovery_status"], saved["sources"]) == (
        "https://raenest.com",
        "pending",
        [],
    )


async def test_change_of_website_forgets_what_the_scans_had_seen(
    app, auth_client: AsyncClient, job_queue, session_factory, db_session
):
    competitor_id = await add_ready(app, auth_client, job_queue, session_factory)
    competitor = (await db_session.exec(select(Competitor))).one()
    db_session.add(
        ScanSource(competitor_id=competitor.id, url_hash="abc", content_hash="def")
    )
    await db_session.commit()

    await change(auth_client, competitor_id, name="Grey Ltd")
    assert len((await db_session.exec(select(ScanSource))).all()) == 1

    await change(auth_client, competitor_id, main_url="raenest.com")
    assert (await db_session.exec(select(ScanSource))).all() == []


# R-DIS-10: no scan until research requested after the change has saved a report

LONG_AGO = datetime(2027, 1, 1, tzinfo=UTC)
CHANGED = LONG_AGO + timedelta(days=10)


@pytest.fixture
async def watched(db_session, current_user):
    """A competitor with an active schedule and one report from an old run."""
    competitor = Competitor(
        user_id=current_user.id, name="Grey", main_url="https://grey.com"
    )
    db_session.add(competitor)
    db_session.add(
        Schedule(
            user_id=current_user.id,
            frequency="daily",
            day_of_week=None,
            status="active",
            next_run_at=LONG_AGO,
        )
    )
    await db_session.flush()
    await add_report(db_session, current_user, competitor, LONG_AGO)
    await db_session.commit()
    return competitor


async def add_report(db_session, user, competitor, created: datetime) -> None:
    job = Job(
        user_id=user.id,
        competitor_id=competitor.id,
        status="completed",
        created_at=created,
    )
    db_session.add(job)
    await db_session.flush()
    db_session.add(
        Report(
            user_id=user.id,
            competitor_id=competitor.id,
            job_id=job.id,
            content="A report",
        )
    )
    await db_session.flush()


async def due(db_session) -> list[uuid.UUID]:
    found = await JobRepository().list_due_for_scan(
        LONG_AGO + timedelta(days=30), 10, db_session
    )
    return [public_id for _, public_id in found]


async def test_scan_is_due_for_a_competitor_whose_website_never_changed(
    db_session, watched
):
    assert await due(db_session) == [watched.uuid]


async def test_scan_waits_after_a_change_of_website_until_newer_research_has_a_report(
    db_session, watched, current_user
):
    """AC-DIS-9."""
    watched.website_changed_at = CHANGED
    await db_session.commit()
    assert await due(db_session) == []

    # A run asked for before the change does not count, whenever it finished.
    await add_report(db_session, current_user, watched, CHANGED - timedelta(hours=1))
    await db_session.commit()
    assert await due(db_session) == []

    await add_report(db_session, current_user, watched, CHANGED + timedelta(hours=1))
    await db_session.commit()
    assert await due(db_session) == [watched.uuid]
