"""Records a new research job, ready for its first step to be queued."""

from datetime import datetime
from typing import Any

from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.enums import ResearchStep
from src.agent.state import JOB_TYPES
from src.agent.steps import FIRST_STEP, state_to_json
from src.competitors.models import Competitor
from src.custom_logging import get_logger
from src.research.enums import TriggerSource
from src.research.models import Job, JobCheckpoint
from src.research.pipes import initial_state
from src.research.repository import JobCheckpointRepository, JobRepository

log = get_logger(__name__)


async def add_job(
    competitor: Competitor,
    trigger_source: TriggerSource,
    release_at: datetime | None,
    job_repo: JobRepository,
    checkpoint_repo: JobCheckpointRepository,
    session: AsyncSession,
    created_at: datetime | None = None,
    scan_context: dict[str, Any] | None = None,
) -> tuple[Job, JobCheckpoint]:
    """
    The caller commits. `release_at` is set only for jobs started on a timer, and
    `scan_context` holds what an alert scan compares against.
    """
    job = await job_repo.create(
        Job(
            user_id=competitor.user_id,
            competitor_id=competitor.id,
            job_type=JOB_TYPES[trigger_source],
            created_at=created_at,
        ),
        session,
    )
    # Joins the request that asked for the job, if any, to the job's ID.
    log.info(
        "research.job.created",
        correlation_id=str(job.uuid),
        job_type=str(job.job_type),
    )
    state = initial_state(competitor, job.uuid, trigger_source)
    state.update(scan_context or {})  # type: ignore[typeddict-item]
    is_scan = trigger_source == TriggerSource.alert
    checkpoint = JobCheckpoint(
        job_id=job.id,
        step=ResearchStep.scan if is_scan else FIRST_STEP,
        state=state_to_json(state),
        release_at=release_at,
    )
    await checkpoint_repo.add(checkpoint, session)
    return job, checkpoint
