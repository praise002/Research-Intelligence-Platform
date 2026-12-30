"""What the app needs from a job queue. Celery and QStash both provide it."""

from typing import Protocol

from src.jobs.enums import JobTask


class JobQueue(Protocol):
    async def publish(self, task: JobTask, payload: dict, dedup_id: str) -> None:
        """
        Deliver `payload` to the task, at least once. A failed delivery is
        repeated. Raises ServiceError if the message cannot be queued.
        """
        ...
