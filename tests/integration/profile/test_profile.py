import pytest
from httpx import AsyncClient

from src.auth.models import User

URL = "/api/v1/profile"


async def test_get_profile_signed_in_returns_own_profile(
    auth_client: AsyncClient, current_user: User
):
    response = await auth_client.get(URL)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["data"]["email"] == current_user.email


async def test_get_profile_without_token_returns_401(client: AsyncClient):
    response = await client.get(URL)

    assert response.status_code == 401
    assert response.json()["err_code"] == "unauthorized"


async def test_update_profile_changes_company(auth_client: AsyncClient):
    response = await auth_client.patch(URL, json={"company": "Acme"})

    assert response.status_code == 200
    assert response.json()["data"]["company"] == "Acme"


async def test_update_profile_accepts_two_word_first_name(auth_client: AsyncClient):
    response = await auth_client.patch(URL, json={"first_name": "Mary Jane"})

    assert response.json()["data"]["first_name"] == "Mary Jane"


@pytest.mark.parametrize(
    "body", [{"first_name": None}, {"last_name": None}, {"first_name": " "}]
)
async def test_update_profile_invalid_name_returns_422(
    auth_client: AsyncClient, body: dict
):
    response = await auth_client.patch(URL, json=body)

    assert response.status_code == 422
