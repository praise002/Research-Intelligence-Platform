"""
The endpoints QStash delivers job messages to. In development Celery runs the
same work without them.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from src.jobs.dependencies import get_job_dispatcher, signed_by_queue
from src.jobs.dispatch import JobDispatcher
from src.jobs.enums import JobTask
from src.jobs.schemas import DiscoveryMessage, ResearchStepMessage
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
