"""Small helpers shared by the research services."""

import uuid
from datetime import UTC, datetime, timedelta

from src.agent.state import ProductContext, ResearchState, new_state
from src.competitors.enums import DiscoveryStatus
from src.competitors.models import Competitor
from src.competitors.pipes import is_searching, rank_pages
from src.config import settings
from src.jobs.enums import JobTask
from src.jobs.queue import JobQueue
from src.research.enums import TriggerSource

PAGES_NOT_FOUND_WARNING = (
    "The competitor's own pages could not be found, so this report rests on "
    "search results alone."
)


PAGES_STILL_BEING_FOUND_WARNING = (
    "The competitor's own pages were still being found when this report "
    "started, so it rests on search results alone."
)


def daily_limit_key(user_id: uuid.UUID) -> str:
    """Where Redis counts a user's research runs of the day (R-JOB-2)."""
    return f"rate_limit:research:{user_id}"


async def publish_step(queue: JobQueue, job_id: uuid.UUID, sequence: int) -> None:
    await queue.publish(
        JobTask.research_step,
        {"job_id": str(job_id), "sequence": sequence},
        dedup_id=f"research-{job_id}-{sequence}",
    )


def initial_state(
    competitor: Competitor, job_id: uuid.UUID, trigger_source: TriggerSource
) -> ResearchState:
    """The state a run starts from. The competitor's sources must be loaded."""
    state = new_state(
        competitor_id=competitor.uuid,
        competitor_name=competitor.name,
        competitor_url=competitor.main_url,
        user_id=competitor.user_uuid,
        job_id=job_id,
        trigger_source=trigger_source,
        saved_pages=rank_pages(
            (source.url for source in competitor.competitor_sources),
            competitor.main_url,
            settings.SAVED_PAGE_LIMIT,
        ),
        product=ProductContext(
            id=competitor.product.uuid,
            name=competitor.product.name,
            website=competitor.product.website,
            description=competitor.product.description,
        ),
    )
    if competitor.discovery_status == DiscoveryStatus.failed:
        state["warnings"].append(PAGES_NOT_FOUND_WARNING)
    elif is_searching(competitor):
        state["warnings"].append(PAGES_STILL_BEING_FOUND_WARNING)
    return state


def interval_start(now: datetime, interval: timedelta) -> datetime:
    """The start of the interval `now` is in; they are counted from 1970."""
    seconds = interval.total_seconds()
    return datetime.fromtimestamp(now.timestamp() // seconds * seconds, UTC)


def release_times(
    count: int,
    now: datetime,
    taken: dict[datetime, int],
    group_size: int,
    interval: timedelta,
) -> list[datetime]:
    """
    When each of `count` new jobs may be queued (R-SCH-2). Time is cut into
    intervals, each holding `group_size` jobs; `taken` counts those already in
    them. The new jobs fill the first free places, from the current interval on.
    """
    slot = interval_start(now, interval)
    used = dict(taken)
    times: list[datetime] = []
    while len(times) < count:
        if used.get(slot, 0) >= group_size:
            slot += interval
            continue
        used[slot] = used.get(slot, 0) + 1
        times.append(slot)
    return times
