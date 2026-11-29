from datetime import UTC, datetime, timedelta
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from src.schedule.enums import ScheduleFrequency, Weekday
from src.schedule.models import Schedule


@cache
def known_timezones() -> frozenset[str]:
    """IANA zone names. "localtime" means the server's own zone, so it is left out."""
    return frozenset(available_timezones() - {"localtime"})


def next_run(schedule: Schedule, after: datetime) -> datetime:
    """
    The first time after `after` that the schedule is due, in UTC. It runs at
    most once on a date in its own zone, and never again on the date of its last
    run (D37). When the clocks change, a skipped time runs that much later and a
    repeated one runs the first time only.
    """
    zone = ZoneInfo(schedule.timezone)
    first_day = after.astimezone(zone).date()
    if schedule.last_run_at:
        ran_on = schedule.last_run_at.astimezone(zone).date()
        first_day = max(first_day, ran_on + timedelta(days=1))
    weekdays = list(Weekday)  # Monday first, as date.weekday() counts
    # Nine days always hold a weekday later than `after`.
    for offset in range(9):
        day = first_day + timedelta(days=offset)
        if (
            schedule.frequency == ScheduleFrequency.weekly
            and weekdays[day.weekday()] != schedule.day_of_week
        ):
            continue
        local = datetime.combine(day, schedule.scheduled_time, tzinfo=zone)
        run = local.astimezone(UTC)
        if run > after:
            return run
    raise ValueError("The schedule has no day to run on")
