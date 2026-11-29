"""Hands a queue message to the code that does the work. Both queues use it."""

import asyncio
from collections.abc import Awaitable, Callable

from langchain_core.tracers.langchain import wait_for_all_tracers
from pydantic import BaseModel
from redis.asyncio import Redis

from src.alerts.delivery import AlertDeliveryService
from src.competitors.service import CompetitorService
from src.db.database import session_factory
from src.jobs.enums import JobTask
from src.jobs.queue import JobQueue
from src.jobs.schemas import (
    AlertDeliveryMessage,
    DiscoveryMessage,
    ReportDeliveryMessage,
    ReportSweepMessage,
    ResearchStepMessage,
    ScheduleDispatchMessage,
)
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
}

Handler = Callable[[BaseModel], Awaitable[None]]


class JobDispatcher:
    def __init__(self, handlers: dict[JobTask, Handler]) -> None:
        self.handlers = handlers

    async def run(self, task: JobTask, message: BaseModel) -> None:
        """Returns when the message is dealt with; raises to have it redelivered."""
        await self.handlers[task](message)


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
        await CompetitorService().run_discovery(message.competitor_id, session_factory)

    async def report_delivery(message: ReportDeliveryMessage) -> None:
        await ReportDeliveryService().deliver(message.report_id, session_factory)

    async def alert_delivery(message: AlertDeliveryMessage) -> None:
        await AlertDeliveryService().deliver(message.alert_id, session_factory)

    async def report_sweep(message: ReportSweepMessage) -> None:
        await ReportDeliveryService().queue_stranded(queue, session_factory)
        await AlertDeliveryService().queue_stranded(queue, session_factory)

    async def schedule_dispatch(message: ScheduleDispatchMessage) -> None:
        await ScheduledResearchService().dispatch(queue, session_factory)

    return JobDispatcher(
        {
            JobTask.research_step: research_step,
            JobTask.discovery: discovery,
            JobTask.report_delivery: report_delivery,
            JobTask.alert_delivery: alert_delivery,
            JobTask.report_sweep: report_sweep,
            JobTask.schedule_dispatch: schedule_dispatch,
        }
    )
