"""AC-OPS-2 (R-OPS-2): one ID finds a job in the logs, Sentry and its trace."""

# The job fixtures are imported from the research tests and named as arguments.
# ruff: noqa: F401, F811

import logging
import re
import uuid

import pytest
import structlog
from langchain_core.runnables.config import var_child_runnable_config

from src.agent.fakes import FakeLLM
from src.jobs.dispatch import MESSAGES, JobDispatcher
from src.jobs.enums import JobTask
from tests.integration.research.test_steps import Worker, competitor, start

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def lines(caplog, event: str) -> list[str]:
    messages = (ANSI.sub("", record.getMessage()) for record in caplog.records)
    return [message for message in messages if event in message]


class WatchingLLM(FakeLLM):
    """Notes what is bound to the logs and the trace while the model is called."""

    def __init__(self) -> None:
        super().__init__()
        self.logged: list[str | None] = []
        self.traced: list[str | None] = []

    async def call_query_generator(self, system_prompt: str, competitor_context: str):
        bound = structlog.contextvars.get_contextvars()
        self.logged.append(bound.get("correlation_id"))
        config = var_child_runnable_config.get() or {}
        self.traced.append(config.get("metadata", {}).get("correlation_id"))
        return await super().call_query_generator(system_prompt, competitor_context)


async def test_dispatch_binds_the_job_id_to_logs_and_trace(
    start, job_queue, session_factory, caplog
):
    caplog.set_level(logging.INFO)
    job_id = await start()
    llm = WatchingLLM()
    worker = Worker(job_queue, session_factory, llm=llm)
    dispatcher = JobDispatcher(
        {JobTask.research_step: lambda m: worker.deliver(m.job_id, m.sequence)}
    )
    caplog.clear()
    _, payload, _ = job_queue.messages[0]

    await dispatcher.run(
        JobTask.research_step, MESSAGES[JobTask.research_step](**payload)
    )

    assert llm.logged == [str(job_id)]
    assert llm.traced == [str(job_id)]
    [completed] = lines(caplog, "research.step.completed")
    assert f"correlation_id={job_id}" in completed
    assert "correlation_id" not in structlog.contextvars.get_contextvars()


@pytest.mark.parametrize(
    "task, field",
    [
        (JobTask.discovery, "competitor_id"),
        (JobTask.report_delivery, "report_id"),
        (JobTask.alert_delivery, "alert_id"),
    ],
)
async def test_dispatch_binds_the_record_id_of_other_tasks(task: JobTask, field: str):
    seen = []

    async def handler(_message) -> None:
        seen.append(structlog.contextvars.get_contextvars().get("correlation_id"))

    record_id = uuid.uuid4()

    await JobDispatcher({task: handler}).run(task, MESSAGES[task](**{field: record_id}))

    assert seen == [str(record_id)]


async def test_report_delivery_is_logged_under_its_job_id(
    start, job_queue, session_factory, monkeypatch, caplog
):
    from src.reports.delivery import ReportDeliveryService

    async def send(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr("src.reports.delivery.send_report_email", send)
    caplog.set_level(logging.INFO)
    job_id = await start()
    await Worker(job_queue, session_factory).drain()
    [report_id] = [
        payload["report_id"]
        for task, payload, _ in job_queue.messages
        if task == JobTask.report_delivery
    ]

    await ReportDeliveryService().deliver(uuid.UUID(report_id), session_factory)

    [sent] = lines(caplog, "report.delivery.sent")
    assert f"correlation_id={job_id}" in sent


async def test_requesting_research_logs_the_request_id_with_the_job_id(
    auth_client, competitor, caplog
):
    caplog.set_level(logging.INFO)

    response = await auth_client.post(
        "/api/v1/research/trigger",
        json={"competitor_id": str(competitor.uuid)},
        headers={"X-Request-ID": "request-42"},
    )

    job_id = response.json()["data"]["job_id"]
    [created] = lines(caplog, "research.job.created")
    assert f"correlation_id={job_id}" in created
    assert "request_id=request-42" in created
