"""
The endpoints QStash delivers job messages to. In development Celery runs the
same work without them.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from src.jobs.dependencies import get_job_dispatcher, signed_by_queue
from src.jobs.dispatch import JobDispatcher
from src.jobs.enums import JobTask
from src.jobs.schemas import (
    AlertDeliveryMessage,
    DiscoveryMessage,
    ReportDeliveryMessage,
    ReportSweepMessage,
    ResearchStepMessage,
    RetentionMessage,
    ScheduleDispatchMessage,
)
from src.schemas import ApiResponse, ErrorResponse, ValidationErrorResponse

router = APIRouter()

Dispatcher = Annotated[JobDispatcher, Depends(get_job_dispatcher)]

_errors = {
    401: {"model": ErrorResponse, "description": "Missing or bad signature"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
    500: {"model": ErrorResponse, "description": "Step failed; deliver again"},
    503: {"model": ErrorResponse, "description": "Step already running"},
}


@router.post(
    f"/{JobTask.research_step}",
    response_model=ApiResponse[None],
    summary="Run a research step",
    description="Called by the job queue only. A repeated delivery changes nothing.",
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.research_step))],
)
async def run_research_step(
    message: ResearchStepMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.research_step, message)
    return ApiResponse(message="Step handled")


@router.post(
    f"/{JobTask.discovery}",
    response_model=ApiResponse[None],
    summary="Discover a competitor's pages",
    description="Called by the job queue only. A repeated delivery changes nothing.",
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.discovery))],
)
async def run_discovery(
    message: DiscoveryMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.discovery, message)
    return ApiResponse(message="Discovery handled")


@router.post(
    f"/{JobTask.report_delivery}",
    response_model=ApiResponse[None],
    summary="Email a finished report",
    description="Called by the job queue only. A sent report is not sent again.",
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.report_delivery))],
)
async def run_report_delivery(
    message: ReportDeliveryMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.report_delivery, message)
    return ApiResponse(message="Delivery handled")


@router.post(
    f"/{JobTask.report_sweep}",
    response_model=ApiResponse[None],
    summary="Queue unsent report and alert emails",
    description=(
        "Called on a timer by the job queue only. It also sends the monthly cost "
        "alert when one is due. Send an empty object."
    ),
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.report_sweep))],
)
async def run_report_sweep(
    message: ReportSweepMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.report_sweep, message)
    return ApiResponse(message="Sweep handled")


@router.post(
    f"/{JobTask.schedule_dispatch}",
    response_model=ApiResponse[None],
    summary="Start due research",
    description="Called on a timer by the job queue only. Send an empty object.",
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.schedule_dispatch))],
)
async def run_schedule_dispatch(
    message: ScheduleDispatchMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.schedule_dispatch, message)
    return ApiResponse(message="Dispatch handled")


@router.post(
    f"/{JobTask.alert_delivery}",
    response_model=ApiResponse[None],
    summary="Email an alert",
    description="Called by the job queue only. A sent alert is not sent again.",
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.alert_delivery))],
)
async def run_alert_delivery(
    message: AlertDeliveryMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.alert_delivery, message)
    return ApiResponse(message="Delivery handled")


@router.post(
    f"/{JobTask.retention}",
    response_model=ApiResponse[None],
    summary="Remove expired data",
    description=(
        "Called daily by the job queue only. Removes expired reports, alerts and "
        "jobs, and erases accounts whose grace period is over. Send an empty object."
    ),
    responses=_errors,
    dependencies=[Depends(signed_by_queue(JobTask.retention))],
)
async def run_retention(
    message: RetentionMessage, dispatcher: Dispatcher
) -> ApiResponse[None]:
    await dispatcher.run(JobTask.retention, message)
    return ApiResponse(message="Retention handled")
