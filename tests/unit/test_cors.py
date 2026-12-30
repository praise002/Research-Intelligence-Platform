"""The browser frontend calls the API cross-origin: every method a route uses must pass CORS."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config import settings
from src.main import app
from src.middleware import CORS_METHODS, register_middleware

FRONTEND = "http://frontend.test"


def app_for_frontend() -> FastAPI:
    """The real middleware, with the frontend listed as an allowed origin."""
    small = FastAPI()
    config = settings.model_copy(
        update={"BACKEND_CORS_ORIGINS": [FRONTEND], "ALLOWED_HOSTS": ["testserver"]}
    )
    register_middleware(small, config)

    @small.put("/api/v1/admin/users/{user_id}/plan")
    def plan(user_id: str) -> dict:
        return {}

    return small


def route_methods() -> set[str]:
    """Every method of every route, read from the OpenAPI document (app.routes hides routers)."""
    return {
        method.upper()
        for operations in app.openapi()["paths"].values()
        for method in operations
        if method.upper() not in {"HEAD", "OPTIONS"}
    }


def test_every_method_a_route_uses_is_allowed_by_cors():
    """The admin plan change is a PUT; it was refused in browsers until PUT was allowed."""
    used = route_methods()
    assert {"GET", "POST", "PUT", "PATCH", "DELETE"} <= used, (
        f"the check saw only {sorted(used)}"
    )
    missing = used - set(CORS_METHODS)
    assert not missing, f"routes use {sorted(missing)} but CORS refuses them"


def test_a_preflight_for_put_is_accepted_from_the_frontend():
    client = TestClient(app_for_frontend())
    response = client.options(
        "/api/v1/admin/users/some-id/plan",
        headers={
            "Origin": FRONTEND,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND
    assert "PUT" in response.headers["access-control-allow-methods"]


def test_a_preflight_from_another_site_is_still_refused():
    client = TestClient(app_for_frontend())
    response = client.options(
        "/api/v1/admin/users/some-id/plan",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "PUT",
        },
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
