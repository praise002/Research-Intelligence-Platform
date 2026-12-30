import re
import time
import uuid

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.sessions import SessionMiddleware

from src.config import Settings, settings
from src.custom_logging import get_logger

log = get_logger(__name__)

# Every method a route uses, because the browser frontend calls the API cross-origin and a
# preflight for any other method is refused. tests/unit/test_cors.py checks this against the routes.
CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]

SKIP_LOGGING_PATHS = {"/health", "/", "/api/v1/docs"}
REQUEST_ID_HEADER = "X-Request-ID"
# A client-supplied ID is logged only if it cannot inject into the logs.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def register_middleware(app: FastAPI, config: Settings = settings) -> None:
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """Give each request an ID and log its start and end."""
        supplied = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = supplied if _SAFE_REQUEST_ID.match(supplied) else uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        quiet = request.url.path in SKIP_LOGGING_PATHS
        started = time.perf_counter()

        if not quiet:
            log.info(
                "request.received",
                method=request.method,
                path=request.url.path,
                client_ip=request.client.host if request.client else "unknown",
            )

        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id

        if not quiet:
            log.info(
                "request.completed",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
        return response

    app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.all_cors_origins,
        allow_methods=CORS_METHODS,
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.all_allowed_hosts)
