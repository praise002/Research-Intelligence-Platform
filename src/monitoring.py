"""
One ID per piece of work, and reporting failures to Sentry (R-OPS-2, R-OPS-8).

Errors the app logs are reported by `report_errors`, grouped by event name.
Sentry's own integrations report unhandled exceptions and errors that
libraries log. Without a Sentry DSN, none of this sends anything.
"""

import asyncio
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import sentry_sdk
import structlog
from sentry_sdk.integrations.logging import ignore_logger
from sentry_sdk.utils import event_from_exception, exc_info_from_error

from src.config import settings

ERROR_METHODS = {"error", "exception", "critical"}
FLUSH_SECONDS = 2


def configure_sentry(dsn: str, **options) -> None:
    # Local variables can hold keys, addresses and page text.
    options = {"traces_sample_rate": 1.0, "include_local_variables": False} | options
    sentry_sdk.init(dsn=dsn, **options)
    # The app's own logs are reported by `report_errors`, not as raw lines.
    ignore_logger("src.*")


def init_sentry() -> None:
    """For each process that does work: the API and the Celery worker."""
    if settings.SENTRY_DSN and settings.ENVIRONMENT != "local":
        configure_sentry(str(settings.SENTRY_DSN))


@contextmanager
def correlated(correlation_id: uuid.UUID | None) -> Iterator[None]:
    """Every log line and Sentry event inside carries the ID. None adds nothing."""
    if correlation_id is None:
        yield
        return
    value = str(correlation_id)
    with structlog.contextvars.bound_contextvars(correlation_id=value):
        with sentry_sdk.new_scope() as scope:
            scope.set_tag("correlation_id", value)
            yield


def report_errors(_logger, method: str, event_dict: dict) -> dict:
    """A structlog processor: sends each error the app logs to Sentry."""
    client = sentry_sdk.get_client()
    if method not in ERROR_METHODS or not client.is_active():
        return event_dict
    name = str(event_dict.get("event"))
    event: dict = {}
    hint: dict = {}
    exc_info = event_dict.get("exc_info") or (method == "exception")
    if exc_info:
        error = sys.exc_info() if exc_info is True else exc_info
        if exc_info_from_error(error)[0] is not None:
            event, hint = event_from_exception(error, client_options=client.options)
    fingerprint = [name]
    if event:
        fingerprint.append(event["exception"]["values"][-1]["type"])
    with sentry_sdk.new_scope() as scope:
        scope.set_context(
            "log",
            {
                key: str(value)
                for key, value in event_dict.items()
                if key not in ("event", "exc_info")
            },
        )
        sentry_sdk.capture_event(
            {**event, "message": name, "level": "error", "fingerprint": fingerprint},
            hint=hint,
        )
    return event_dict


async def flush_reports() -> None:
    """A serverless process may be frozen once it has answered."""
    if sentry_sdk.get_client().is_active():
        await asyncio.to_thread(sentry_sdk.flush, FLUSH_SECONDS)
