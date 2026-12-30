# ruff: noqa: F811  (fixtures imported from test_password are redefined as arguments)
"""Spec 019: sign-in says when it restored an account waiting to be erased."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.auth.models import User
from tests.integration.auth.test_password import (  # noqa: F401  (fixtures)
    AUTH,
    EMAIL,
    NEW_PASSWORD,
    PASSWORD,
    account,
    bearer,
    code_from,
    login,
    no_rate_limit,
    outbox,
    register,
    verify,
)

CALLBACK = f"{AUTH}/google/callback"
EXCHANGE = f"{AUTH}/token/exchange"
GRACE = timedelta(days=30)


async def wait_to_be_erased(
    db_session, email: str, age: timedelta = timedelta(0), disabled: bool = False
) -> None:
    """What `DELETE /profile` leaves behind, or an admin's deletion."""
    user = (
        await db_session.exec(select(User).where(User.email == email.lower()))
    ).one()
    user.is_active = False
    user.deletion_requested_at = datetime.now(UTC) - age
    if disabled:
        user.disabled_at = datetime.now(UTC)
    db_session.add(user)
    await db_session.commit()


def query(response) -> dict:
    from urllib.parse import parse_qs, urlparse

    return {
        k: v[0]
        for k, v in parse_qs(urlparse(response.headers["location"]).query).items()
    }


async def test_login_of_an_account_waiting_to_be_erased_says_restored(
    client: AsyncClient, account: dict, db_session
):
    await wait_to_be_erased(db_session, EMAIL)

    response = await login(client)

    assert response.status_code == 200
    assert response.json()["data"]["restored"] is True
    profile = await client.get(
        "/api/v1/profile", headers=bearer(response.json()["data"]["access"])
    )
    assert profile.status_code == 200


async def test_login_of_a_normal_account_is_not_restored(
    client: AsyncClient, account: dict
):
    response = await login(client)

    assert response.json()["data"]["restored"] is False


async def test_login_after_the_grace_period_is_refused_without_tokens(
    client: AsyncClient, account: dict, db_session
):
    await wait_to_be_erased(db_session, EMAIL, age=GRACE + timedelta(minutes=1))

    response = await login(client)

    assert response.status_code == 403
    assert "access" not in response.json().get("data", {})


async def test_login_of_an_account_an_admin_disabled_is_refused(
    client: AsyncClient, account: dict, db_session
):
    await wait_to_be_erased(db_session, EMAIL, disabled=True)

    response = await login(client)

    assert response.status_code == 403
    assert "access" not in response.json().get("data", {})


async def test_google_exchange_says_restored_and_the_redirect_does_not(
    client: AsyncClient, google_signin, db_session
):
    await client.get(CALLBACK)
    await wait_to_be_erased(db_session, google_signin["email"])

    redirect = await client.get(CALLBACK)
    exchanged = await client.post(EXCHANGE, json={"code": query(redirect)["code"]})

    assert set(query(redirect)) == {"code", "is_new"}
    assert exchanged.json()["data"]["restored"] is True


@pytest.mark.parametrize("returning", [False, True])
async def test_google_exchange_of_a_normal_account_is_not_restored(
    client: AsyncClient, google_signin, returning: bool
):
    if returning:
        await client.get(CALLBACK)

    redirect = await client.get(CALLBACK)
    exchanged = await client.post(EXCHANGE, json={"code": query(redirect)["code"]})

    assert exchanged.json()["data"]["restored"] is False


async def test_exchanging_a_code_twice_is_still_refused(
    client: AsyncClient, google_signin
):
    code = query(await client.get(CALLBACK))["code"]

    await client.post(EXCHANGE, json={"code": code})
    again = await client.post(EXCHANGE, json={"code": code})

    assert again.status_code == 401
    assert again.json()["err_code"] == "invalid_login_code"


async def test_verify_email_is_not_restored_for_an_ordinary_verification(
    client: AsyncClient, outbox, code_from
):
    await register(client)

    response = await verify(client, await code_from())

    assert response.json()["data"]["restored"] is False


async def test_verify_email_says_restored_when_it_cleared_a_deletion(
    client: AsyncClient, outbox, code_from, db_session
):
    await register(client)
    await wait_to_be_erased(db_session, EMAIL)

    response = await verify(client, await code_from())

    assert response.status_code == 200
    assert response.json()["data"]["restored"] is True


async def test_refresh_and_change_password_have_no_restored_field(
    client: AsyncClient, account: dict
):
    refreshed = await client.post(
        f"{AUTH}/token/refresh", headers=bearer(account["refresh"])
    )
    changed = await client.post(
        f"{AUTH}/change-password",
        headers=bearer(refreshed.json()["data"]["access"]),
        json={
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_new_password": NEW_PASSWORD,
        },
    )

    assert changed.status_code == 200
    assert "restored" not in refreshed.json()["data"]
    assert "restored" not in changed.json()["data"]


async def test_openapi_shows_restored_on_the_three_sign_in_routes(client: AsyncClient):
    paths = (await client.get("/api/v1/openapi.json")).json()
    schemas = paths["components"]["schemas"]

    for route in ("login", "verify-email", "token/exchange"):
        ref = paths["paths"][f"/api/v1/auth/{route}"]["post"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]["$ref"]
        data = schemas[ref.split("/")[-1]]["properties"]["data"]
        name = (data.get("$ref") or data["anyOf"][0]["$ref"]).split("/")[-1]
        assert "restored" in schemas[name]["properties"]
