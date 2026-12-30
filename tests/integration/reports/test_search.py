"""Searching report history (R-REP-4, AC-REP-3)."""

import pytest
from httpx import AsyncClient

REPORTS = "/api/v1/reports"


def ids(response) -> list[str]:
    return [item["id"] for item in response.json()["data"]]


async def test_search_reports_returns_only_matches_newest_first(
    auth_client: AsyncClient, current_user, save_report
):
    old = await save_report(current_user, age=60, content="Pricing rose to $49.")
    await save_report(current_user, age=30, content="A new careers page.")
    new = await save_report(current_user, age=1, content="Their price is now $59.")

    response = await auth_client.get(REPORTS, params={"q": "prices"})

    assert response.status_code == 200
    assert ids(response) == [str(new.uuid), str(old.uuid)]  # "price" and "pricing"
    assert response.json()["meta"]["total"] == 2
    assert "content" not in response.json()["data"][0]


async def test_search_reports_finds_a_price(
    auth_client: AsyncClient, current_user, save_report
):
    match = await save_report(current_user, content="The Pro plan costs $12.50.")
    await save_report(current_user, content="The Pro plan costs $15.")

    response = await auth_client.get(REPORTS, params={"q": "$12.50"})

    assert ids(response) == [str(match.uuid)]


async def test_search_reports_excludes_other_users(
    auth_client: AsyncClient, current_user, other_user, save_report
):
    await save_report(other_user, content="Enterprise pricing changed.")
    own = await save_report(current_user, content="Enterprise pricing changed.")

    response = await auth_client.get(REPORTS, params={"q": "enterprise"})

    assert ids(response) == [str(own.uuid)]
    assert response.json()["meta"]["total"] == 1


async def test_search_reports_requires_every_word_unless_told_otherwise(
    auth_client: AsyncClient, current_user, save_report
):
    both = await save_report(current_user, age=2, content="Free plan and API.")
    one = await save_report(current_user, age=1, content="Free trial only.")

    every = await auth_client.get(REPORTS, params={"q": "free api"})
    either = await auth_client.get(REPORTS, params={"q": "api or trial"})
    without = await auth_client.get(REPORTS, params={"q": "free -api"})

    assert ids(every) == [str(both.uuid)]
    assert ids(either) == [str(one.uuid), str(both.uuid)]
    assert ids(without) == [str(one.uuid)]


async def test_search_reports_paginates(
    auth_client: AsyncClient, current_user, save_report
):
    reports = [
        await save_report(current_user, age=age, content="Pricing") for age in (1, 2)
    ]

    response = await auth_client.get(
        REPORTS, params={"q": "pricing", "limit": 1, "offset": 1}
    )

    assert ids(response) == [str(reports[1].uuid)]
    assert response.json()["meta"] == {"total": 2, "limit": 1, "offset": 1}


@pytest.mark.parametrize("query", ["zebra", "the", "'", "((:*&!", "a\x00b"])
async def test_search_reports_without_a_match_is_empty(
    auth_client: AsyncClient, current_user, save_report, query: str
):
    await save_report(current_user, content="The pricing page.")

    response = await auth_client.get(REPORTS, params={"q": query})

    assert response.status_code == 200
    assert response.json()["data"] == []
    assert response.json()["meta"]["total"] == 0


@pytest.mark.parametrize("query", ["", "   ", "a" * 201])
async def test_search_reports_bad_query_is_422(auth_client: AsyncClient, query: str):
    response = await auth_client.get(REPORTS, params={"q": query})

    assert response.status_code == 422
    assert "q" in response.json()["errors"]
