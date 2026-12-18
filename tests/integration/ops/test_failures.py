"""R-OPS-8: failures of the database or a service end quickly and are reported."""

# The job fixtures are imported from the research tests and named as arguments.
# ruff: noqa: F401, F811

import asyncio
import time

import pytest
from sqlalchemy import text

from src.agent.fakes import FakeLLM
from src.config import settings
from src.custom_logging import get_logger
from src.db.database import connection_settings, create_engine
from src.exceptions import AgentError
from src.jobs.dispatch import MESSAGES, JobDispatcher
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepFailed
from tests.integration.research.test_steps import Worker, competitor, start


class DownLLM(FakeLLM):
    async def call_query_generator(self, system_prompt: str, competitor_context: str):
        raise AgentError("model down")


def named(events: list[dict], message: str) -> list[dict]:
    return [event for event in events if event.get("message") == message]


async def test_database_that_never_answers_fails_fast(monkeypatch):
    async def silent(_reader, writer) -> None:
        await asyncio.sleep(5)
        writer.close()

    monkeypatch.setattr(settings, "DB_CONNECT_TIMEOUT_SECONDS", 0.5)
    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    engine = create_engine(f"postgresql+asyncpg://u:p@127.0.0.1:{port}/db")
    started = time.monotonic()

    with pytest.raises(TimeoutError):
        async with engine.connect():
            pass

    assert time.monotonic() - started < 3
    await engine.dispose()
    server.close()


async def test_slow_database_statement_is_stopped(monkeypatch):
    monkeypatch.setattr(settings, "DB_COMMAND_TIMEOUT_SECONDS", 0.3)
    engine = create_engine(settings.DATABASE_URL)

    with pytest.raises(TimeoutError):
        async with engine.connect() as connection:
            await connection.execute(text("SELECT pg_sleep(3)"))

    await engine.dispose()


def test_migrations_have_no_statement_timeout():
    _, connect_args = connection_settings(
        "postgresql+asyncpg://u:p@db:5432/app", limit_statements=False
    )

    assert "command_timeout" not in connect_args
    assert connect_args["timeout"] == settings.DB_CONNECT_TIMEOUT_SECONDS


async def test_job_that_fails_for_good_is_reported_once_with_its_id(
    start, job_queue, session_factory, sentry_events
):
    job_id = await start()
    worker = Worker(job_queue, session_factory, llm=DownLLM())
    dispatcher = JobDispatcher(
        {JobTask.research_step: lambda m: worker.deliver(m.job_id, m.sequence)}
    )
    message = MESSAGES[JobTask.research_step](job_id=job_id, sequence=0)

    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await dispatcher.run(JobTask.research_step, message)
    assert named(sentry_events, "research.job.failed") == []
    await dispatcher.run(JobTask.research_step, message)

    [event] = named(sentry_events, "research.job.failed")
    assert event["tags"]["correlation_id"] == str(job_id)
    assert event["fingerprint"][0] == "research.job.failed"
    assert event["exception"]["values"][-1]["type"] == "AgentError"


async def test_error_log_is_reported_once_and_grouped_by_event(sentry_events):
    log = get_logger("src.providers.example")

    log.error("example.search.failed", error="timed out")
    log.warning("example.page.unreadable")

    [event] = sentry_events
    assert event["message"] == "example.search.failed"
    assert event["fingerprint"] == ["example.search.failed"]
    assert event["contexts"]["log"]["error"] == "timed out"


async def test_unhandled_request_error_is_reported(app, sentry_events):
    from httpx import ASGITransport, AsyncClient

    from src.db.database import get_session

    async def broken_session():
        raise OSError("database down")
        yield

    app.dependency_overrides[get_session] = broken_session
    await app.state.redis.start_session(
        "user:00000000-0000-0000-0000-000000000000", "s", "j", 60
    )
    from src.auth.security import create_access_token

    token = create_access_token(
        {
            "user_id": "00000000-0000-0000-0000-000000000000",
            "email": "a@b.co",
            "sid": "s",
        }
    )
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        response = await http.get(
            "/api/v1/profile", headers={"Authorization": f"Bearer {token}"}
        )

    assert response.status_code == 500
    assert named(sentry_events, "request.unhandled_error")


async def test_sentry_events_hold_no_local_variables(sentry_events):
    log = get_logger("src.example")
    try:
        secret = "do-not-send"
        raise ValueError(f"broken after {len(secret)} characters")
    except ValueError:
        log.error("example.crashed", exc_info=True)

    [event] = sentry_events
    frames = event["exception"]["values"][-1]["stacktrace"]["frames"]
    assert all("vars" not in frame for frame in frames)
    assert "do-not-send" not in str(event["contexts"])
