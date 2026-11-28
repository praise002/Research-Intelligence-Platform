from httpx import AsyncClient

from src.auth.models import User


async def test_get_profile_signed_in_returns_own_profile(
    auth_client: AsyncClient, current_user: User
):
    response = await auth_client.get("/api/v1/profile")

    assert response.status_code == 200
    assert response.json()["email"] == current_user.email


async def test_get_profile_without_token_returns_401(client: AsyncClient):
    response = await client.get("/api/v1/profile")

    assert response.status_code == 401
    assert response.json()["err_code"] == "unauthorized"


async def test_update_profile_changes_company(auth_client: AsyncClient):
    response = await auth_client.patch("/api/v1/profile", json={"company": "Acme"})

    assert response.status_code == 200
    assert response.json()["company"] == "Acme"
