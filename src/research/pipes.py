"""Small helpers shared by the research services."""

import uuid

from src.jobs.enums import JobTask
from src.jobs.queue import JobQueue


async def publish_step(queue: JobQueue, job_id: uuid.UUID, sequence: int) -> None:
    await queue.publish(
        JobTask.research_step,
        {"job_id": str(job_id), "sequence": sequence},
        dedup_id=f"research-{job_id}-{sequence}",
    )
