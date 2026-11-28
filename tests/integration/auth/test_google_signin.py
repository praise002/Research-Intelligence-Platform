from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from httpx import AsyncClient

CALLBACK = "/api/v1/auth/google/callback"
EXCHANGE = "/api/v1/auth/token/exchange"


def query(response) -> dict:
    return {
        k: v[0]
        for k, v in parse_qs(urlparse(response.headers["location"]).query).items()
    }


async def test_google_callback_new_user_redirects_with_code_only(
    client: AsyncClient, google_signin
):
    """R-15: tokens must not appear in a URL."""
    response = await client.get(CALLBACK)

    assert response.status_code == 307
    assert set(query(response)) == {"code", "is_new"}
    assert query(response)["is_new"] == "true"


async def test_exchange_login_code_works_once(client: AsyncClient, google_signin):
    code = query(await client.get(CALLBACK))["code"]

    first = await client.post(EXCHANGE, json={"code": code})
    second = await client.post(EXCHANGE, json={"code": code})

    assert first.status_code == 200
    access = first.json()["data"]["access"]
    profile = await client.get(
        "/api/v1/profile", headers={"Authorization": f"Bearer {access}"}
    )
    assert profile.json()["data"]["first_name"] == "Mary Jane"
    assert profile.json()["data"]["last_name"] == ""
    assert profile.json()["data"]["email"] == "mary.jane@example.com"
    assert second.status_code == 401
    assert second.json()["err_code"] == "invalid_login_code"


async def test_google_callback_returning_user_is_not_new(
    client: AsyncClient, google_signin
):
    await client.get(CALLBACK)

    assert query(await client.get(CALLBACK))["is_new"] == "false"


async def test_google_callback_succeeds_when_email_fails(
    client: AsyncClient, google_signin
):
    """R-03: a broken mail template or server must not fail sign-in."""
    with patch("src.mail.render_mjml_template", side_effect=RuntimeError("mail down")):
        response = await client.get(CALLBACK)

    assert response.status_code == 307


async def test_google_callback_without_email_returns_401(
    client: AsyncClient, google_signin, google_user: dict
):
    google_user.pop("email")

    response = await client.get(CALLBACK)

    assert response.status_code == 401
    assert response.json()["err_code"] == "google_auth_failed"
