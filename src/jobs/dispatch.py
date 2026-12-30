"""Hands a queue message to the code that does the work. Both queues use it."""

import asyncio
from collections.abc import Awaitable, Callable

from langchain_core.tracers.langchain import wait_for_all_tracers
from pydantic import BaseModel
from redis.asyncio import Redis

from src.alerts.delivery import AlertDeliveryService
from src.auth.redis import RedisService
from src.competitors.service import CompetitorService
from src.costs.service import BudgetAlertService
from src.custom_logging import get_logger
from src.db.database import session_factory
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from src.jobs.queue import JobQueue
from src.jobs.schemas import (
    AlertDeliveryMessage,
    DiscoveryMessage,
    ReportDeliveryMessage,
    ReportSweepMessage,
    ResearchStepMessage,
    RetentionMessage,
    ScheduleDispatchMessage,
)
from src.monitoring import correlated, flush_reports
from src.privacy.retention import RetentionService
from src.reports.delivery import ReportDeliveryService
from src.research.clients import live_research_clients
from src.research.runner import ResearchStepService
from src.research.scheduled import ScheduledResearchService
from src.tracing import tracing_enabled

MESSAGES: dict[JobTask, type[BaseModel]] = {
    JobTask.research_step: ResearchStepMessage,
    JobTask.discovery: DiscoveryMessage,
    JobTask.report_delivery: ReportDeliveryMessage,
    JobTask.alert_delivery: AlertDeliveryMessage,
    JobTask.report_sweep: ReportSweepMessage,
    JobTask.schedule_dispatch: ScheduleDispatchMessage,
    JobTask.retention: RetentionMessage,
}

Handler = Callable[[BaseModel], Awaitable[None]]

log = get_logger(__name__)

# What a message is about; the first it has is the delivery's correlation ID.
ID_FIELDS = ("job_id", "report_id", "alert_id", "competitor_id")


class JobDispatcher:
    def __init__(self, handlers: dict[JobTask, Handler]) -> None:
        self.handlers = handlers

    async def run(self, task: JobTask, message: BaseModel) -> None:
        """Returns when the message is dealt with; raises to have it redelivered."""
        record_id = next(
            (getattr(message, name) for name in ID_FIELDS if hasattr(message, name)),
            None,
        )
        try:
            with correlated(record_id):
                try:
                    await self.handlers[task](message)
                except (JobStepBusy, JobStepFailed):  # expected; already logged
                    raise
                except Exception:
                    log.error("job.delivery.crashed", task=str(task), exc_info=True)
                    raise
        finally:
            await flush_reports()


def build_dispatcher(redis: Redis, queue: JobQueue) -> JobDispatcher:
    async def research_step(message: ResearchStepMessage) -> None:
        try:
            await ResearchStepService().run_step(
                message.job_id,
                message.sequence,
                queue,
                session_factory,
                lambda: live_research_clients(redis),
            )
        finally:
            # A serverless process may be frozen once it has answered.
            if tracing_enabled():
                await asyncio.to_thread(wait_for_all_tracers)

    async def discovery(message: DiscoveryMessage) -> None:
        await CompetitorService().run_discovery(
            message.competitor_id, message.run, session_factory
        )

    async def report_delivery(message: ReportDeliveryMessage) -> None:
        await ReportDeliveryService().deliver(message.report_id, session_factory)

    async def alert_delivery(message: AlertDeliveryMessage) -> None:
        await AlertDeliveryService().deliver(message.alert_id, session_factory)

    async def report_sweep(message: ReportSweepMessage) -> None:
        await ReportDeliveryService().queue_stranded(queue, session_factory)
        await AlertDeliveryService().queue_stranded(queue, session_factory)
        await BudgetAlertService().check(session_factory)

    async def schedule_dispatch(message: ScheduleDispatchMessage) -> None:
        await ScheduledResearchService().dispatch(queue, session_factory)

    async def retention(message: RetentionMessage) -> None:
        await RetentionService().run(session_factory, RedisService(redis))

    return JobDispatcher(
        {
            JobTask.research_step: research_step,
            JobTask.discovery: discovery,
            JobTask.report_delivery: report_delivery,
            JobTask.alert_delivery: alert_delivery,
            JobTask.report_sweep: report_sweep,
            JobTask.schedule_dispatch: schedule_dispatch,
            JobTask.retention: retention,
        }
    )
