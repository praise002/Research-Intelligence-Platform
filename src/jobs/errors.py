from fastapi import FastAPI, status
from fastapi.requests import Request
from fastapi.responses import JSONResponse

from src.errors import failure, register_handlers
from src.jobs.exceptions import InvalidSignature, JobStepBusy, JobStepFailed


async def busy_handler(_request: Request, exc: JobStepBusy) -> JSONResponse:
    response = failure(status.HTTP_503_SERVICE_UNAVAILABLE, exc.message, exc.error_code)
    if exc.retry_after:
        # QStash waits this long before it delivers again.
        response.headers["Retry-After"] = str(exc.retry_after)
    return response


def register_job_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            InvalidSignature: status.HTTP_401_UNAUTHORIZED,
            # Any answer outside 2xx makes the queue deliver again.
            JobStepFailed: status.HTTP_500_INTERNAL_SERVER_ERROR,
        },
    )
    app.add_exception_handler(JobStepBusy, busy_handler)  # type: ignore[arg-type]
