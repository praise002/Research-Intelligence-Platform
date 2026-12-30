"""R-OPS-4: admins review the reports that scored or were rated low."""

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.db.models import Competitor, Feedback, Report
from src.reports.enums import ReportStatus

URL = "/api/v1/admin/reports/review"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


@pytest.fixture
async def owner(db_session: AsyncSession) -> User:
    user = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
async def reports(db_session: AsyncSession, owner: User) -> dict[str, Report]:
    """One report per case, each older than the one before it."""
    competitor = Competitor(
        user_id=owner.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(competitor)
    await db_session.flush()
    saved: dict[str, Report] = {}
    cases = (
        ("low_score", 3.75, None),
        ("at_the_bar", 4.0, None),
        ("rated_two", 4.5, 2),
        ("rated_three", 4.5, 3),
        ("low_both", 2.0, 1),
        ("ungraded", None, None),
        ("ungraded_rated_one", None, 1),
    )
    for age, (name, score, rating) in enumerate(cases):
        report = Report(
            user_id=owner.id,
            competitor_id=competitor.id,
            content=f"Text of {name}",
            quality_score=score,
            sources_count=6,
            status=ReportStatus.completed,
            created_at=datetime.now(UTC) - timedelta(hours=age),
        )
        db_session.add(report)
        await db_session.flush()
        if rating:
            db_session.add(
                Feedback(
                    report_id=report.id,
                    user_id=owner.id,
                    rating=rating,
                    comment=f"Comment on {name}",
                )
            )
        saved[name] = report
    await db_session.commit()
    return saved


LISTED = ["low_score", "rated_two", "low_both", "ungraded_rated_one"]


async def test_review_list_holds_low_scoring_and_low_rated_reports(
    admin_client: AsyncClient, reports, owner
):
    response = await admin_client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["data"]] == [
        str(reports[name].uuid) for name in LISTED
    ]
    assert body["meta"] == {"total": 4, "limit": 20, "offset": 0}
    rated = body["data"][1]
    assert set(rated) == {
        "id",
        "job_id",
        "user_id",
        "competitor",
        "reasons",
        "rating",
        "comment",
        "sources_count",
        "created_at",
    }
    assert rated["rating"] == 2
    assert rated["comment"] == "Comment on rated_two"
    assert [item["reasons"] for item in body["data"]] == [
        ["low_score"],
        ["low_rating"],
        ["low_score", "low_rating"],
        ["low_rating"],
    ]
    assert "quality_score" not in response.text
    assert rated["user_id"] == str(owner.uuid)
    assert rated["competitor"]["name"] == "Acme"
    assert body["data"][0]["rating"] is None
    assert "Text of" not in response.text


async def test_review_list_is_paged(admin_client: AsyncClient, reports):
    body = (await admin_client.get(URL, params={"limit": 1, "offset": 2})).json()

    assert [item["id"] for item in body["data"]] == [str(reports["low_both"].uuid)]
    assert body["meta"] == {"total": 4, "limit": 1, "offset": 2}


async def test_review_report_returns_the_text_and_logs_the_read(
    admin_client: AsyncClient, admin, reports, owner, caplog
):
    caplog.set_level(logging.INFO)
    report = reports["rated_two"]
    admin_id = admin.uuid

    response = await admin_client.get(f"{URL}/{report.uuid}")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["content"] == "Text of rated_two"
    assert data["rating"] == 2
    [line] = [
        ANSI.sub("", record.getMessage())
        for record in caplog.records
        if "admin.report.read" in record.getMessage()
    ]
    assert f"admin_id={admin_id}" in line
    assert f"report_id={report.uuid}" in line
    assert f"owner_id={owner.uuid}" in line


@pytest.mark.parametrize("name", ["at_the_bar", "rated_three", "ungraded"])
async def test_review_report_not_on_the_list_is_404(
    admin_client: AsyncClient, reports, name: str
):
    response = await admin_client.get(f"{URL}/{reports[name].uuid}")

    assert response.status_code == 404
    assert "Text of" not in response.text


async def test_review_report_unknown_is_404(admin_client: AsyncClient):
    response = await admin_client.get(f"{URL}/{uuid.uuid4()}")

    assert response.status_code == 404


@pytest.mark.parametrize("path", ["", "/{id}"], ids=["list", "report"])
async def test_review_refuses_a_user_token(
    client: AsyncClient, current_user, token_for, reports, path: str
):
    url = URL + path.format(id=reports["low_score"].id)
    token = await token_for(current_user)

    response = await client.get(url, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert "Text of" not in response.text


async def test_review_without_token_is_401(client: AsyncClient):
    assert (await client.get(URL)).status_code == 401
