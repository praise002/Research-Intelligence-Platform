from collections.abc import Awaitable, Callable
from http import HTTPStatus

from fastapi import FastAPI, status
from fastapi.exceptions import RequestValidationError
from fastapi.requests import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from src.custom_logging import get_logger
from src.exceptions import (
    AgentError,
    ARCIPError,
    GuardrailError,
    InsufficientPermission,
    NotFound,
    RateLimitExceeded,
    ResearchJobError,
    ServiceError,
    UnprocessableEntity,
)

log = get_logger(__name__)


def failure(
    status_code: int, message: str, err_code: str, **extra: object
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "failure",
            "message": message,
            "err_code": err_code,
            **extra,
        },
    )


def create_exception_handler(
    status_code: int,
) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
    async def handler(_request: Request, exc: ARCIPError) -> JSONResponse:
        return failure(status_code, exc.message, exc.error_code)

    return handler  # type: ignore[return-value]


def register_handlers(app: FastAPI, mapping: dict[type[ARCIPError], int]) -> None:
    for exception, status_code in mapping.items():
        app.add_exception_handler(exception, create_exception_handler(status_code))


def register_global_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            NotFound: status.HTTP_404_NOT_FOUND,
            InsufficientPermission: status.HTTP_403_FORBIDDEN,
            UnprocessableEntity: status.HTTP_422_UNPROCESSABLE_CONTENT,
            RateLimitExceeded: status.HTTP_429_TOO_MANY_REQUESTS,
            ServiceError: status.HTTP_500_INTERNAL_SERVER_ERROR,
            AgentError: status.HTTP_503_SERVICE_UNAVAILABLE,
            ResearchJobError: status.HTTP_503_SERVICE_UNAVAILABLE,
            GuardrailError: status.HTTP_422_UNPROCESSABLE_CONTENT,
        },
    )
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore
    app.add_exception_handler(HTTPException, http_exception_handler)  # type: ignore
    app.add_exception_handler(Exception, internal_server_error_handler)


def validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = {str(error["loc"][-1]): error["msg"] for error in exc.errors()}
    return failure(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Validation error",
        "validation_error",
        errors=errors,
    )


async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    """Unknown routes, wrong methods and the like, in the same shape."""
    code = HTTPStatus(exc.status_code).phrase.lower().replace(" ", "_")
    response = failure(exc.status_code, str(exc.detail), code)
    response.headers.update(exc.headers or {})
    return response


def internal_server_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    log.error("request.unhandled_error", error=str(exc), exc_info=exc)
    return failure(500, "Internal server error", "internal_server_error")
