from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRoute

from src.admin.auth_router import router as admin_auth_router
from src.admin.router import router as admin_router
from src.admin.users_router import router as admin_users_router
from src.alerts.router import router as alerts_router
from src.auth.redis import RedisService
from src.auth.router import router as auth_router
from src.competitors.router import router as competitors_router
from src.config import settings
from src.custom_logging import setup_logging
from src.error_registry import register_all_error_handlers
from src.jobs.router import router as jobs_router
from src.middleware import register_middleware
from src.monitoring import init_sentry
from src.plans.router import router as plans_router
from src.privacy.router import router as privacy_router
from src.products.router import router as products_router
from src.profile.router import router as profile_router
from src.providers.redis_client import create_redis
from src.reports.router import router as reports_router
from src.research.router import router as research_router
from src.schedule.router import router as schedule_router
from src.schemas import ValidationErrorResponse
from src.tracing import configure_tracing

VERSION = "v1"
DESCRIPTION = """
## Automated Research & Competitive Intelligence Platform API

An intelligent platform for automating research and gathering competitive intelligence.
"""

setup_logging()

configure_tracing()

init_sentry()


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_client = create_redis(settings.REDIS_URL)
    app.state.redis_client = redis_client
    app.state.redis = RedisService(redis_client)
    yield
    await redis_client.aclose()


def custom_generate_unique_id(route: APIRoute) -> str:
    tag = route.tags[0] if route.tags else "default"
    return f"{tag}-{route.name}"


app = FastAPI(
    title=settings.PROJECT_NAME,
    description=DESCRIPTION,
    version=VERSION,
    lifespan=lifespan,
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    generate_unique_id_function=custom_generate_unique_id,
    contact={"name": "Reve admin"},
)

register_all_error_handlers(app)
register_middleware(app)

app.include_router(auth_router, prefix=f"/api/{VERSION}/auth", tags=["Auth"])
app.include_router(profile_router, prefix=f"/api/{VERSION}/profile", tags=["Profile"])
app.include_router(privacy_router, prefix=f"/api/{VERSION}/profile", tags=["Profile"])
app.include_router(plans_router, prefix=f"/api/{VERSION}/profile", tags=["Profile"])
app.include_router(
    products_router, prefix=f"/api/{VERSION}/products", tags=["Products"]
)
app.include_router(
    competitors_router, prefix=f"/api/{VERSION}/competitors", tags=["Competitors"]
)
app.include_router(
    research_router, prefix=f"/api/{VERSION}/research", tags=["Research"]
)
app.include_router(reports_router, prefix=f"/api/{VERSION}/reports", tags=["Reports"])
app.include_router(alerts_router, prefix=f"/api/{VERSION}/alerts", tags=["Alerts"])
app.include_router(jobs_router, prefix=f"/api/{VERSION}/jobs", tags=["Jobs"])
app.include_router(
    schedule_router, prefix=f"/api/{VERSION}/schedule", tags=["Schedule"]
)
app.include_router(
    admin_auth_router, prefix=f"/api/{VERSION}/admin/auth", tags=["Admin auth"]
)
app.include_router(admin_router, prefix=f"/api/{VERSION}/admin", tags=["Admin"])
app.include_router(admin_users_router, prefix=f"/api/{VERSION}/admin", tags=["Admin"])


def custom_openapi():
    """Show our validation error body in the docs instead of FastAPI's default."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    schemas["HTTPValidationError"] = ValidationErrorResponse.model_json_schema()
    schemas.pop("ValidationError", None)
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi  # type: ignore


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url=f"/api/{VERSION}/docs")


@app.get(
    "/health",
    tags=["Health"],
    summary="Health check",
    description="Returns ok while the application is running.",
    responses={200: {"content": {"application/json": {"example": {"status": "ok"}}}}},
)
async def health_check():
    return {"status": "ok"}
