"""Dependencies for job publishing and for the endpoints QStash calls."""

from typing import Annotated

from fastapi import Depends, Header, Request

from src.config import settings
from src.jobs.dispatch import JobDispatcher, build_dispatcher
from src.jobs.enums import JobTask
from src.jobs.exceptions import InvalidSignature
from src.jobs.queue import JobQueue
from src.providers.qstash_client import QStashQueue, is_valid_signature, job_url


def get_job_queue() -> JobQueue:
    if settings.JOB_QUEUE == "qstash":
        return QStashQueue()
    # Celery is installed only in development.
    from src.tasks.celery_app import CeleryQueue

    return CeleryQueue()


def signed_by_queue(task: JobTask):
    """Refuses any call that QStash did not sign for this task's address."""

    async def verify(
        request: Request,
        signature: Annotated[str, Header(alias="Upstash-Signature")] = "",
    ) -> None:
        body = await request.body()
        if not is_valid_signature(signature, body, job_url(task)):
            raise InvalidSignature()

    return verify


def get_job_dispatcher(
    request: Request, queue: Annotated[JobQueue, Depends(get_job_queue)]
) -> JobDispatcher:
    return build_dispatcher(request.app.state.redis_client, queue)
