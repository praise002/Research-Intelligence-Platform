"""Spec 013.2: asking for a competitor's pages to be searched again."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.auth.models import User
from src.competitors.dependencies import get_site_discovery
from src.competitors.discovery import SiteDiscovery
from src.competitors.models import Competitor
from src.competitors.service import CompetitorService
from src.config import settings
from src.exceptions import ServiceError
from src.jobs.exceptions import JobStepFailed
from tests.integration.competitors.conftest import live_site, make_discovery
from tests.integration.competitors.test_discovery import sitemap_site
from tests.integration.products.conftest import ensure_product

URL = "/api/v1/competitors"


@pytest.fixture
def entries(db_session):
    """Rows of the user audit log, oldest first."""

    async def read() -> list:
        from sqlmodel import col

        from src.audit.models import AuditLog

        result = await db_session.exec(select(AuditLog).order_by(col(AuditLog.id)))
        return list(result.all())

    return read


def down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused")


def only_home_and_pricing(request: httpx.Request) -> httpx.Response:
    if request.url.path in ("/", "/pricing"):
        return httpx.Response(200)
    return httpx.Response(404)


def use_site(app, handler) -> None:
    app.dependency_overrides[get_site_discovery] = lambda: make_discovery(handler)


async def add(client: AsyncClient) -> str:
    response = await client.post(
        URL,
        json={
            "product_id": await ensure_product(client),
            "name": "Grey",
            "main_url": "grey.com",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


async def read(client: AsyncClient, competitor_id: str) -> dict:
    return (await client.get(f"{URL}/{competitor_id}")).json()["data"]


async def ask(client: AsyncClient, competitor_id: str):
    return await client.post(f"{URL}/{competitor_id}/discover")


async def deliver_all(app, job_queue, session_factory) -> None:
    """What a worker does with each queued message, in order."""
    discovery = app.dependency_overrides[get_site_discovery]()
    for _, payload, _ in list(job_queue.messages):
        await CompetitorService(discovery=discovery).run_discovery(
            uuid.UUID(payload["competitor_id"]),
            payload.get("run", 0),
            session_factory,
        )


async def fail_discovery(app, client, job_queue, session_factory) -> str:
    """A competitor whose site was down when it was added."""
    use_site(app, down)
    competitor_id = await add(client)
    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await deliver_all(app, job_queue, session_factory)
    await deliver_all(app, job_queue, session_factory)
    assert (await read(client, competitor_id))["discovery_status"] == "failed"
    job_queue.messages.clear()
    return competitor_id


async def make_stale(session_factory, competitor_id: str, minutes: int) -> None:
    async with session_factory() as session:
        query = select(Competitor).where(Competitor.uuid == uuid.UUID(competitor_id))
        competitor = (await session.exec(query)).one()
        competitor.discovery_requested_at = datetime.now(UTC) - timedelta(
            minutes=minutes
        )
        await session.commit()


async def test_discover_failed_competitor_becomes_ready_when_the_site_is_back(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    """AC-DIS-3."""
    competitor_id = await fail_discovery(app, auth_client, job_queue, session_factory)
    use_site(app, live_site)

    response = await ask(auth_client, competitor_id)

    assert response.status_code == 202
    assert response.json()["data"]["discovery_status"] == "pending"
    assert job_queue.messages == [
        (
            "discovery",
            {"competitor_id": competitor_id, "run": 1},
            f"discovery-{competitor_id}-1",
        )
    ]
    await deliver_all(app, job_queue, session_factory)
    saved = await read(auth_client, competitor_id)
    assert saved["discovery_status"] == "ready"
    assert len(saved["sources"]) == 5


async def test_discover_ready_competitor_gets_its_pages_replaced(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    use_site(app, live_site)
    competitor_id = await add(auth_client)
    await deliver_all(app, job_queue, session_factory)
    use_site(app, sitemap_site(["/", "/changelog"]))
    job_queue.messages.clear()

    await ask(auth_client, competitor_id)
    await deliver_all(app, job_queue, session_factory)

    saved = await read(auth_client, competitor_id)
    assert saved["discovery_status"] == "ready"
    assert sorted(s["url"] for s in saved["sources"]) == [
        "https://grey.com/",
        "https://grey.com/changelog",
    ]


@pytest.mark.parametrize("status", ["pending", "discovering"])
async def test_discover_while_a_search_runs_is_refused(
    auth_client: AsyncClient, job_queue, session_factory, status: str
):
    """AC-DIS-4."""
    competitor_id = await add(auth_client)
    async with session_factory() as session:
        query = select(Competitor).where(Competitor.uuid == uuid.UUID(competitor_id))
        competitor = (await session.exec(query)).one()
        competitor.discovery_status = status
        await session.commit()
    job_queue.messages.clear()

    response = await ask(auth_client, competitor_id)

    assert response.status_code == 409
    assert response.json()["err_code"] == "discovery_in_progress"
    assert job_queue.messages == []


async def test_discover_a_search_requested_long_ago_is_started_again(
    auth_client: AsyncClient, job_queue, session_factory
):
    """AC-DIS-4: after 15 minutes the earlier search is taken to be lost."""
    competitor_id = await add(auth_client)
    await make_stale(session_factory, competitor_id, minutes=16)
    job_queue.messages.clear()

    response = await ask(auth_client, competitor_id)

    assert response.status_code == 202
    assert [payload["run"] for _, payload, _ in job_queue.messages] == [1]


async def test_discover_a_search_requested_minutes_ago_is_still_running(
    auth_client: AsyncClient, session_factory
):
    competitor_id = await add(auth_client)
    await make_stale(session_factory, competitor_id, minutes=14)

    assert (await ask(auth_client, competitor_id)).status_code == 409


async def test_discover_that_fails_keeps_the_old_pages(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    """AC-DIS-5."""
    use_site(app, live_site)
    competitor_id = await add(auth_client)
    await deliver_all(app, job_queue, session_factory)
    before = (await read(auth_client, competitor_id))["sources"]
    use_site(app, down)
    job_queue.messages.clear()

    await ask(auth_client, competitor_id)
    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await deliver_all(app, job_queue, session_factory)
    await deliver_all(app, job_queue, session_factory)

    saved = await read(auth_client, competitor_id)
    assert saved["discovery_status"] == "failed"
    assert saved["sources"] == before


async def test_discover_that_finds_only_guessed_pages_keeps_the_old_pages(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    """AC-DIS-5, R-DIS-6: a thinner list never replaces a real one."""
    use_site(app, sitemap_site(["/", "/pricing", "/changelog", "/blog/launch"]))
    competitor_id = await add(auth_client)
    await deliver_all(app, job_queue, session_factory)
    before = (await read(auth_client, competitor_id))["sources"]
    assert len(before) == 4
    use_site(app, only_home_and_pricing)
    job_queue.messages.clear()

    await ask(auth_client, competitor_id)
    await deliver_all(app, job_queue, session_factory)

    saved = await read(auth_client, competitor_id)
    assert saved["discovery_status"] == "ready"
    assert saved["sources"] == before


async def test_discover_with_guessed_pages_saves_them_when_there_are_no_old_ones(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    competitor_id = await fail_discovery(app, auth_client, job_queue, session_factory)
    use_site(app, only_home_and_pricing)

    await ask(auth_client, competitor_id)
    await deliver_all(app, job_queue, session_factory)

    saved = await read(auth_client, competitor_id)
    assert [s["url"] for s in saved["sources"]] == [
        "https://grey.com",
        "https://grey.com/pricing",
    ]


async def test_discover_message_of_an_earlier_search_changes_nothing(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    """R-DIS-11, AC-DIS-8's rule: only the latest search may save."""
    competitor_id = await fail_discovery(app, auth_client, job_queue, session_factory)
    use_site(app, live_site)
    await ask(auth_client, competitor_id)

    calls: list[str] = []

    class Spy(SiteDiscovery):
        async def discover(self, base_url: str):
            calls.append(base_url)
            return await super().discover(base_url)

    spy = Spy(resolver=make_discovery().resolver)
    await CompetitorService(discovery=spy).run_discovery(
        uuid.UUID(competitor_id), 0, session_factory
    )

    saved = await read(auth_client, competitor_id)
    assert (saved["discovery_status"], saved["sources"]) == ("pending", [])
    assert calls == []


async def test_discover_queued_message_without_a_number_counts_as_search_zero():
    from src.jobs.schemas import DiscoveryMessage

    message = DiscoveryMessage(competitor_id=uuid.uuid4())

    assert message.run == 0


async def test_discover_when_the_queue_is_down_marks_discovery_failed(
    app, auth_client: AsyncClient, job_queue, session_factory
):
    competitor_id = await fail_discovery(app, auth_client, job_queue, session_factory)
    job_queue.error = ServiceError("The job queue is unavailable")

    response = await ask(auth_client, competitor_id)

    assert response.status_code == 202
    assert response.json()["data"]["discovery_status"] == "failed"


async def test_discover_competitor_of_another_user_returns_404(
    auth_client: AsyncClient, db_session, job_queue
):
    """AC-DIS-6."""
    other = User(first_name="Other", last_name="User", email="other@example.com")
    db_session.add(other)
    await db_session.flush()
    competitor = Competitor(
        user_id=other.id, name="Theirs", main_url="https://grey.com"
    )
    db_session.add(competitor)
    await db_session.commit()

    response = await ask(auth_client, str(competitor.uuid))

    assert response.status_code == 404
    assert response.json()["err_code"] == "not_found"
    assert job_queue.messages == []


async def test_discover_unknown_competitor_returns_404(auth_client: AsyncClient):
    assert (await ask(auth_client, str(uuid.uuid4()))).status_code == 404


async def test_discover_without_a_token_returns_401(client: AsyncClient):
    assert (await ask(client, str(uuid.uuid4()))).status_code == 401


async def test_discover_asked_too_often_returns_429(
    auth_client: AsyncClient, session_factory
):
    """AC-DIS-6."""
    competitor_id = await add(auth_client)

    codes = [(await ask(auth_client, competitor_id)).status_code for _ in range(7)]

    assert codes[-1] == 429
    assert 429 not in codes[:5]


async def test_discover_request_is_recorded_in_the_audit_log(
    app, auth_client: AsyncClient, job_queue, session_factory, entries
):
    """R-DIS-7."""
    competitor_id = await fail_discovery(app, auth_client, job_queue, session_factory)

    await ask(auth_client, competitor_id)
    await ask(auth_client, competitor_id)  # refused: leaves no row

    # Other tests may have left rows behind: the log cannot be emptied.
    actions = [
        row.action for row in await entries() if str(row.target_id) == competitor_id
    ]
    assert actions == ["competitor.created", "competitor.rediscovery_requested"]
