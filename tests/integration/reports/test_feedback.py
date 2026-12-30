"""Rating a report: R-REP-5 and AC-REP-5."""

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

REPORTS = "/api/v1/reports"


def url(report_id: uuid.UUID) -> str:
    return f"{REPORTS}/{report_id}/feedback"


@pytest.fixture
async def report(current_user, save_report):
    return await save_report(current_user)


async def test_add_feedback_saves_it_and_shows_it_on_the_report(
    auth_client: AsyncClient, report
):
    created = await auth_client.post(
        url(report.uuid), json={"rating": 4, "comment": "  Missed the API price.  "}
    )

    body = created.json()
    assert created.status_code == 201
    assert body["status"] == "success"
    assert set(body["data"]) == {"id", "rating", "comment", "created_at"}
    assert (body["data"]["rating"], body["data"]["comment"]) == (
        4,
        "Missed the API price.",
    )
    read = await auth_client.get(url(report.uuid))
    assert read.status_code == 200
    assert read.json()["data"] == body["data"]
    full = await auth_client.get(f"{REPORTS}/{report.uuid}")
    assert full.json()["data"]["feedback"] == body["data"]


@pytest.mark.parametrize("comment", [None, "", "   "])
async def test_add_feedback_without_a_comment(
    auth_client: AsyncClient, report, comment: str | None
):
    response = await auth_client.post(
        url(report.uuid), json={"rating": 1, "comment": comment}
    )

    assert response.status_code == 201
    assert response.json()["data"]["comment"] is None


async def test_add_feedback_removes_characters_the_database_refuses(
    auth_client: AsyncClient, report
):
    response = await auth_client.post(
        url(report.uuid),
        content=b'{"rating": 5, "comment": "a\\u0000b\\ud800c"}',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 201
    assert response.json()["data"]["comment"] == "abc"


async def test_add_feedback_twice_is_409_and_keeps_the_first(
    auth_client: AsyncClient, report
):
    await auth_client.post(url(report.uuid), json={"rating": 5})

    second = await auth_client.post(url(report.uuid), json={"rating": 1})

    assert second.status_code == 409
    assert second.json() == {
        "status": "failure",
        "message": "You've already rated this report",
        "err_code": "feedback_already_exists",
    }
    assert (await auth_client.get(url(report.uuid))).json()["data"]["rating"] == 5


@pytest.mark.parametrize(
    "body, field",
    [
        ({"rating": 0}, "rating"),
        ({"rating": 6}, "rating"),
        ({"rating": 4.5}, "rating"),
        ({"rating": "5"}, "rating"),
        ({"rating": True}, "rating"),
        ({}, "rating"),
        ({"rating": 3, "comment": "a" * 2001}, "comment"),
    ],
)
async def test_add_feedback_invalid_body_is_422(
    auth_client: AsyncClient, report, body: dict, field: str
):
    response = await auth_client.post(url(report.uuid), json=body)

    assert response.status_code == 422
    assert field in response.json()["errors"]
    assert (await auth_client.get(url(report.uuid))).status_code == 404


async def test_get_feedback_before_rating_is_404(auth_client: AsyncClient, report):
    response = await auth_client.get(url(report.uuid))

    assert response.status_code == 404
    assert response.json()["message"] == "Feedback not found"


async def test_feedback_on_another_users_report_is_404(
    auth_client: AsyncClient, other_user, save_report, db_session: AsyncSession
):
    from sqlmodel import select

    from src.reports.models import Feedback

    theirs = await save_report(other_user)

    added = await auth_client.post(url(theirs.uuid), json={"rating": 1})
    read = await auth_client.get(url(theirs.uuid))

    for response in (added, read):
        assert response.status_code == 404
        assert response.json()["message"] == "Report not found"
    assert (await db_session.exec(select(Feedback))).all() == []


async def test_feedback_needs_a_token(client: AsyncClient):
    target = url(uuid.uuid4())

    assert (await client.get(target)).status_code == 401
    assert (await client.post(target, json={"rating": 5})).status_code == 401


async def test_add_feedback_on_a_report_deleted_meanwhile_is_not_found(
    report, current_user, db_session: AsyncSession, session_factory
):
    from src.exceptions import NotFound
    from src.reports.service import ReportService

    report_id, user_id = report.id, current_user.id
    public_id = report.uuid
    async with session_factory() as session:
        loaded = await ReportService().get_owned(public_id, user_id, session)
    await db_session.delete(await db_session.get(type(report), report_id))
    await db_session.commit()

    async with session_factory() as session:
        with pytest.raises(NotFound, match="Report not found"):
            await ReportService().add_feedback(loaded, 5, None, session)


async def test_add_feedback_concurrent_ratings_save_one(
    committing_client: AsyncClient, committing_user, committing_session
):
    from src.competitors.models import Competitor
    from src.reports.models import Report

    competitor = Competitor(
        user_id=committing_user.id, name="Acme", main_url="https://acme.example"
    )
    committing_session.add(competitor)
    await committing_session.flush()
    saved = Report(
        user_id=committing_user.id, competitor_id=competitor.id, content="# Report"
    )
    committing_session.add(saved)
    await committing_session.commit()

    responses = await asyncio.gather(
        *(committing_client.post(url(saved.uuid), json={"rating": 5}) for _ in range(5))
    )

    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409, 409]
