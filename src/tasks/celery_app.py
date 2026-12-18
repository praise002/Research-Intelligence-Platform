"""
The development job queue (D13). Production uses QStash and does not install
Celery, so nothing else may import this module at load time.

    celery -A src.tasks.celery_app worker --beat --loglevel=info

`--beat` also runs the timers for the report sweep, for scheduled research and
for the daily cleanup; only one process may have it.
"""

import asyncio

from celery import Celery
from celery.schedules import crontab
from kombu.exceptions import OperationalError

from src.config import settings
from src.custom_logging import get_logger, setup_logging
from src.exceptions import ServiceError
from src.jobs.dispatch import MESSAGES, build_dispatcher
from src.jobs.enums import JobTask
from src.monitoring import init_sentry
from src.providers.redis_client import create_redis
from src.tracing import configure_tracing

log = get_logger(__name__)

app = Celery("arcip", broker=settings.CELERY_BROKER_URL)
app.conf.update(
    task_ignore_result=True,  # the database holds every outcome
    task_acks_late=True,  # a message from a killed worker is delivered again
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_hijack_root_logger=False,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        # An unacknowledged message returns after this; longer than any step.
        "visibility_timeout": int(settings.JOB_LEASE_SECONDS * 2),
        "socket_connect_timeout": 5,
    },
)

RUN_JOB = "jobs.run"
PUBLISH_RETRIES = {"max_retries": 2, "interval_start": 0, "interval_step": 0.5}

app.conf.beat_schedule = {
    # A time of day, not an interval: restarts would keep putting that off.
    "retention": {
        "task": RUN_JOB,
        "schedule": crontab(hour=3, minute=0),  # UTC
        "args": [str(JobTask.retention), {}],
    },
    "report-sweep": {
        "task": RUN_JOB,
        "schedule": settings.DELIVERY_SWEEP_INTERVAL_SECONDS,
        "args": [str(JobTask.report_sweep), {}],
    },
    "schedule-dispatch": {
        "task": RUN_JOB,
        "schedule": settings.SCHEDULE_GROUP_INTERVAL_MINUTES * 60,
        "args": [str(JobTask.schedule_dispatch), {}],
    },
}


class CeleryQueue:
    async def publish(self, task: JobTask, payload: dict, dedup_id: str) -> None:
        """Celery keeps no record of IDs; every step is safe to run twice."""
        try:
            await asyncio.to_thread(
                app.send_task,
                RUN_JOB,
                args=[str(task), payload],
                retry_policy=PUBLISH_RETRIES,
            )
        except (OperationalError, OSError) as exc:
            log.error("celery.publish.failed", task=str(task), error=str(exc))
            raise ServiceError("The job queue is unavailable") from exc


async def execute(task: JobTask, payload: dict) -> None:
    """One delivery, with its own Redis connection and event loop."""
    redis = create_redis(settings.REDIS_URL)
    try:
        dispatcher = build_dispatcher(redis, CeleryQueue())
        await dispatcher.run(task, MESSAGES[task].model_validate(payload))
    finally:
        await redis.aclose()


# More deliveries than a step has attempts, so the job itself can give up.
@app.task(name=RUN_JOB, bind=True, max_retries=settings.JOB_STEP_ATTEMPTS + 2)
def run_job(self, task: str, payload: dict) -> None:
    try:
        asyncio.run(execute(JobTask(task), payload))
    except Exception as exc:  # any failure means: deliver again
        log.warning("celery.job.redelivery", task=task, error=str(exc))
        wait = getattr(exc, "retry_after", None) or settings.JOB_RETRY_DELAY_SECONDS
        raise self.retry(exc=exc, countdown=wait) from exc


@app.on_after_configure.connect
def configure_worker(**_: object) -> None:
    setup_logging()
    configure_tracing()
    init_sentry()
