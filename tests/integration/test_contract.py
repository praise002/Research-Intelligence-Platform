"""App-wide behaviour: response shapes, admin removal, hosts, request IDs."""

import pytest
from httpx import ASGITransport, AsyncClient


async def test_admin_page_is_gone(client: AsyncClient):
    assert (await client.get("/admin/")).status_code == 404


async def test_unknown_route_uses_error_shape(client: AsyncClient):
    response = await client.get("/nope")

    assert response.json() == {
        "status": "failure",
        "message": "Not Found",
        "err_code": "not_found",
    }


async def test_validation_error_shape(auth_client: AsyncClient):
    response = await auth_client.post("/api/v1/competitors", json={})

    body = response.json()
    assert response.status_code == 422
    assert body["status"] == "failure"
    assert body["err_code"] == "validation_error"
    assert set(body["errors"]) == {"product_id", "name", "main_url"}


async def test_openapi_validation_schema_matches_real_body(client: AsyncClient):
    schema = (await client.get("/api/v1/openapi.json")).json()

    error = schema["components"]["schemas"]["HTTPValidationError"]
    assert set(error["properties"]) == {"status", "message", "err_code", "errors"}
    assert error["properties"]["errors"]["type"] == "object"


async def test_every_route_is_documented(client: AsyncClient):
    paths = (await client.get("/api/v1/openapi.json")).json()["paths"]

    missing = [
        f"{method.upper()} {path}"
        for path, operations in paths.items()
        if path.startswith("/api/")
        for method, operation in operations.items()
        if not (operation.get("summary") and operation.get("description"))
    ]
    assert missing == []


async def test_response_carries_request_id(client: AsyncClient):
    response = await client.get("/api/v1/profile", headers={"X-Request-ID": "abc-123"})

    assert response.headers["x-request-id"] == "abc-123"


@pytest.mark.parametrize(
    "host, status", [("preview-abc.vercel.app", 200), ("evil.example", 400)]
)
async def test_allowed_hosts_come_from_settings(
    app, host: str, status: int, monkeypatch
):
    from src.config import Settings

    monkeypatch.setenv("VERCEL_URL", "preview-abc.vercel.app")
    from fastapi import FastAPI

    from src.middleware import register_middleware

    probe = FastAPI()
    probe.get("/health")(lambda: {"status": "ok"})
    register_middleware(probe, Settings())
    async with AsyncClient(
        transport=ASGITransport(app=probe), base_url=f"http://{host}"
    ) as http:
        assert (await http.get("/health")).status_code == status
