"""Listing and reading reports (R-REP-4, R-REP-6)."""

import uuid

from httpx import AsyncClient

from src.competitors.models import Competitor

REPORTS = "/api/v1/reports"


async def test_list_reports_newest_first_without_content(
    db_session, auth_client: AsyncClient, current_user, save_report
):
    old = await save_report(current_user, age=60)
    new = await save_report(current_user, age=1)

    response = await auth_client.get(REPORTS)

    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "success"
    assert [item["id"] for item in body["data"]] == [str(new.uuid), str(old.uuid)]
    assert set(body["data"][0]) == {
        "id",
        "status",
        "sources_count",
        "created_at",
        "delivered_at",
        "delivery_status",
        "competitor",
    }
    assert body["data"][0]["sources_count"] == 3
    assert body["data"][0]["competitor"]["id"] == str(
        (await db_session.get(Competitor, new.competitor_id)).uuid
    )
    assert body["meta"] == {"total": 2, "limit": 20, "offset": 0}


async def test_list_reports_paginates(
    auth_client: AsyncClient, current_user, save_report
):
    reports = [await save_report(current_user, age=age) for age in (1, 2, 3)]

    response = await auth_client.get(REPORTS, params={"limit": 1, "offset": 1})

    body = response.json()
    assert response.status_code == 200
    assert [item["id"] for item in body["data"]] == [str(reports[1].uuid)]
    assert body["meta"] == {"total": 3, "limit": 1, "offset": 1}


async def test_list_reports_excludes_other_users(
    auth_client: AsyncClient, other_user, save_report
):
    await save_report(other_user)

    response = await auth_client.get(REPORTS)

    assert response.status_code == 200
    assert response.json()["data"] == []
    assert response.json()["meta"]["total"] == 0


async def test_list_reports_invalid_limit_is_422(auth_client: AsyncClient):
    response = await auth_client.get(REPORTS, params={"limit": 101})

    assert response.status_code == 422
    assert response.json()["err_code"] == "validation_error"


async def test_get_report_returns_content(
    db_session, auth_client: AsyncClient, current_user, save_report
):
    report = await save_report(current_user, content="# Rival\n\nPrices rose.")

    response = await auth_client.get(f"{REPORTS}/{report.uuid}")

    data = response.json()["data"]
    assert response.status_code == 200
    assert data["content"] == "# Rival\n\nPrices rose."
    assert data["competitor"]["id"] == str(
        (await db_session.get(Competitor, report.competitor_id)).uuid
    )
    assert data["feedback"] is None


async def test_get_report_of_another_user_is_404(
    auth_client: AsyncClient, other_user, save_report
):
    report = await save_report(other_user)

    response = await auth_client.get(f"{REPORTS}/{report.uuid}")

    assert response.status_code == 404
    assert response.json() == {
        "status": "failure",
        "message": "Report not found",
        "err_code": "not_found",
    }


async def test_get_report_unknown_id_is_404(auth_client: AsyncClient):
    response = await auth_client.get(f"{REPORTS}/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["message"] == "Report not found"


async def test_reports_need_a_token(client: AsyncClient):
    for url in (REPORTS, f"{REPORTS}/{uuid.uuid4()}"):
        response = await client.get(url)

        assert response.status_code == 401


async def test_responses_never_contain_quality_score(
    auth_client: AsyncClient, current_user, save_report
):
    report = await save_report(current_user)

    for url in (REPORTS, f"{REPORTS}/{report.uuid}"):
        response = await auth_client.get(url)

        assert response.status_code == 200
        assert "quality_score" not in response.text
    schema = await auth_client.get("/api/v1/openapi.json")
    assert REPORTS in schema.json()["paths"]
    assert "quality_score" not in schema.text
