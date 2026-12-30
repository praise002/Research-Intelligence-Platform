"""Spec 009: what users do is recorded in `audit_log`."""

import uuid

import pytest
from httpx import AsyncClient

from tests.integration.products.conftest import ensure_product

COMPETITORS = "/api/v1/competitors"


@pytest.fixture
def entries(entries):
    """The competitor rows only: the product `ensure_product` makes is not the test's."""

    async def read(admin: bool = False) -> list:
        rows = await entries(admin)
        return [row for row in rows if not row.action.startswith("product.")]

    return read


async def add_competitor(client: AsyncClient, name: str = "Grey") -> str:
    response = await client.post(
        COMPETITORS,
        json={
            "product_id": await ensure_product(client),
            "name": name,
            "main_url": "grey.com",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


async def pages_found(db_session) -> None:
    """Research waits for a competitor's pages, so these tests mark them found."""
    from sqlmodel import update

    from src.competitors.enums import DiscoveryStatus
    from src.db.models import Competitor

    await db_session.exec(
        update(Competitor).values(discovery_status=DiscoveryStatus.ready)
    )
    await db_session.commit()


def told(rows: list) -> list[tuple]:
    return [
        (row.action, row.target_type, str(row.target_id), row.changed_fields)
        for row in rows
    ]


async def test_competitor_changes_are_recorded(
    auth_client: AsyncClient, current_user, entries
):
    """AC-AUD-1; a change that changes nothing leaves no row (AC-AUD-2)."""
    competitor_id = await add_competitor(auth_client)
    url = f"{COMPETITORS}/{competitor_id}"

    await auth_client.patch(url, json={"name": "Grey Ltd"})
    await auth_client.patch(url, json={"name": "Grey Ltd"})
    await auth_client.delete(url)

    rows = await entries()
    assert told(rows) == [
        ("competitor.created", "competitor", competitor_id, []),
        ("competitor.updated", "competitor", competitor_id, ["name"]),
        ("competitor.deleted", "competitor", competitor_id, []),
    ]
    assert {(row.actor_id, row.actor_email) for row in rows} == {
        (current_user.uuid, current_user.email)
    }


async def test_refused_requests_are_not_recorded(auth_client: AsyncClient, entries):
    """AC-AUD-2."""
    await add_competitor(auth_client)

    again = await auth_client.post(
        COMPETITORS,
        json={
            "product_id": await ensure_product(auth_client),
            "name": "Grey",
            "main_url": "grey.com",
        },
    )
    missing = await auth_client.delete(f"{COMPETITORS}/{uuid.uuid4()}")

    assert (again.status_code, missing.status_code) == (409, 404)
    assert [row.action for row in await entries()] == ["competitor.created"]


async def test_research_requests_are_recorded_once_each(
    auth_client: AsyncClient, current_user, job_queue, entries, db_session
):
    competitor_id = await add_competitor(auth_client)
    await add_competitor(auth_client, "Raenest")
    await pages_found(db_session)

    one = await auth_client.post(
        "/api/v1/research/trigger", json={"competitor_id": competitor_id}
    )
    every = await auth_client.post("/api/v1/schedule/run-now")

    assert (one.status_code, every.status_code) == (202, 202)
    assert told(await entries())[2:] == [
        ("research.requested", "competitor", competitor_id, []),
        ("research.requested", "user", str(current_user.uuid), []),
    ]


async def test_research_that_cannot_be_queued_is_recorded_with_its_job(
    auth_client: AsyncClient, job_queue, entries, db_session
):
    from src.exceptions import ServiceError

    competitor_id = await add_competitor(auth_client)
    await pages_found(db_session)
    job_queue.error = ServiceError("queue down")

    response = await auth_client.post(
        "/api/v1/research/trigger", json={"competitor_id": competitor_id}
    )

    assert response.status_code == 500  # the job is kept, marked failed
    assert [row.action for row in await entries()] == [
        "competitor.created",
        "research.requested",
    ]


async def test_profile_and_schedule_changes_name_only_the_fields(
    auth_client: AsyncClient, current_user, entries
):
    for _ in range(2):  # the second time changes nothing
        await auth_client.patch("/api/v1/profile", json={"first_name": "Adaeze"})
        await auth_client.patch("/api/v1/schedule", json={"status": "active"})

    rows = await entries()
    assert [(row.action, row.target_type, row.changed_fields) for row in rows] == [
        ("profile.updated", "user", ["first_name"]),
        ("schedule.updated", "schedule", ["status"]),
    ]
    assert "Adaeze" not in str([row.model_dump() for row in rows])


async def test_alerts_switch_is_recorded_by_field_name(
    auth_client: AsyncClient, entries
):
    await auth_client.patch("/api/v1/schedule", json={"alerts_enabled": False})
    await auth_client.patch(
        "/api/v1/schedule", json={"alerts_enabled": False}
    )  # no change

    rows = [row for row in await entries() if row.action == "schedule.updated"]
    assert [row.changed_fields for row in rows] == [["alerts_enabled"]]


async def test_rating_is_recorded_without_its_comment(
    auth_client: AsyncClient, current_user, db_session, entries
):
    from src.db.models import Competitor, Report
    from src.reports.enums import ReportStatus

    competitor = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(competitor)
    await db_session.flush()
    report = Report(
        user_id=current_user.id,
        competitor_id=competitor.id,
        content="Report text",
        sources_count=3,
        status=ReportStatus.completed,
    )
    db_session.add(report)
    await db_session.commit()
    url = f"/api/v1/reports/{report.uuid}/feedback"

    for _ in range(2):  # the second is refused
        await auth_client.post(url, json={"rating": 4, "comment": "private words"})

    rows = await entries()
    assert told(rows) == [("report.rated", "report", str(report.uuid), [])]
    assert "private words" not in str(rows[0].model_dump())


async def test_export_deletion_and_restore_are_recorded(
    auth_client: AsyncClient, current_user, db_session, entries
):
    from src.auth.service import AuthService

    await auth_client.get("/api/v1/profile/export")
    await auth_client.delete("/api/v1/profile")
    await AuthService().cancel_deletion(current_user.id, db_session)

    assert [row.action for row in await entries()] == [
        "privacy.exported",
        "privacy.deletion_requested",
        "privacy.account_restored",
    ]


async def test_rolled_back_action_leaves_no_row(db_session, current_user, entries):
    """R-AUD-1."""
    from src.audit.enums import UserAction
    from src.audit.recorder import record_user_action

    await record_user_action(db_session, current_user.id, UserAction.login)
    await db_session.rollback()

    assert await entries() == []


@pytest.mark.parametrize("fields", [["a secret value"], ["password_hash", "token"]])
async def test_only_column_names_are_accepted(db_session, current_user, fields):
    """R-AUD-3."""
    from src.audit.enums import UserAction
    from src.audit.recorder import record_user_action

    with pytest.raises(ValueError):
        await record_user_action(
            db_session,
            current_user.id,
            UserAction.profile_updated,
            current_user,
            fields,
        )
