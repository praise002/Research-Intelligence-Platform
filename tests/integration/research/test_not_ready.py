"""Research waits until a competitor's pages are found (the 02-competitors gap)."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlmodel import select

from src.competitors.enums import DiscoveryStatus
from src.config import settings
from src.db.models import Competitor, Job
from tests.integration.research.test_trigger import job_total, trigger

RUN_NOW = "/api/v1/schedule/run-now"


async def add(db_session, user_id, name, status, requested_minutes_ago=1):
    row = Competitor(
        user_id=user_id,
        name=name,
        main_url="https://acme.example",
        discovery_status=status,
        discovery_requested_at=datetime.now(UTC)
        - timedelta(minutes=requested_minutes_ago),
    )
    db_session.add(row)
    await db_session.commit()
    return row


async def test_trigger_while_pages_are_being_found_is_refused_and_costs_nothing(
    auth_client: AsyncClient, current_user, db_session
):
    row = await add(db_session, current_user.id, "Acme", DiscoveryStatus.discovering)

    response = await trigger(auth_client, row.uuid)

    assert response.status_code == 409
    assert response.json()["err_code"] == "competitor_not_ready"
    assert await job_total(auth_client) == 0


async def test_trigger_works_once_the_pages_are_saved(
    auth_client: AsyncClient, current_user, db_session
):
    row = await add(db_session, current_user.id, "Acme", DiscoveryStatus.pending)
    assert (await trigger(auth_client, row.uuid)).status_code == 409

    row.discovery_status = DiscoveryStatus.ready
    db_session.add(row)
    await db_session.commit()

    assert (await trigger(auth_client, row.uuid)).status_code == 202


async def test_trigger_after_a_failed_search_goes_ahead(
    auth_client: AsyncClient, current_user, db_session
):
    row = await add(db_session, current_user.id, "Acme", DiscoveryStatus.failed)

    assert (await trigger(auth_client, row.uuid)).status_code == 202


async def test_trigger_after_a_search_was_lost_goes_ahead(
    auth_client: AsyncClient, current_user, db_session
):
    """A search still `pending` after DISCOVERY_STALE_MINUTES is taken as lost."""
    row = await add(
        db_session,
        current_user.id,
        "Acme",
        DiscoveryStatus.pending,
        requested_minutes_ago=settings.DISCOVERY_STALE_MINUTES + 1,
    )

    assert (await trigger(auth_client, row.uuid)).status_code == 202


async def test_run_now_skips_competitors_still_being_searched(
    auth_client: AsyncClient, current_user, db_session, job_queue
):
    ready = await add(db_session, current_user.id, "Ready", DiscoveryStatus.ready)
    await add(db_session, current_user.id, "Waiting", DiscoveryStatus.discovering)

    response = await auth_client.post(RUN_NOW)

    assert response.status_code == 202
    assert response.json()["message"] == "Research started for 1 of 2 competitors"
    jobs = (
        await db_session.exec(select(Job).execution_options(populate_existing=True))
    ).all()
    assert [job.competitor_uuid for job in jobs] == [ready.uuid]
    assert len(job_queue.messages) == 1


async def test_a_run_after_a_failed_search_carries_the_warning(
    auth_client: AsyncClient, current_user, db_session
):
    from src.db.models import JobCheckpoint

    row = await add(db_session, current_user.id, "Acme", DiscoveryStatus.failed)
    await trigger(auth_client, row.uuid)

    checkpoint = (
        await db_session.exec(
            select(JobCheckpoint).execution_options(populate_existing=True)
        )
    ).one()
    assert any(
        "own pages could not be found" in w for w in checkpoint.state["warnings"]
    )
