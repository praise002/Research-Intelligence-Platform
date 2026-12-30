"""AC-SCH-2: when a schedule is next due, including across daylight saving (D37)."""

from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.db.models import Schedule
from src.schedule.pipes import next_run

LONDON = "Europe/London"  # 2027: clocks go forward 28 March, back 31 October


def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def schedule(**fields) -> Schedule:
    fields = {"frequency": "daily", "day_of_week": None, **fields}
    return Schedule(user_id=uuid4(), **fields)


@pytest.mark.parametrize(
    "after, expected",
    [
        (utc(2027, 1, 4, 6), utc(2027, 1, 4, 7)),  # later today
        (utc(2027, 1, 4, 7), utc(2027, 1, 5, 7)),  # exactly due: tomorrow
        (utc(2027, 1, 4, 9), utc(2027, 1, 5, 7)),  # passed
    ],
)
def test_next_run_daily_uses_local_time(after: datetime, expected: datetime):
    lagos = schedule(scheduled_time=time(8), timezone="Africa/Lagos")

    assert next_run(lagos, after) == expected


@pytest.mark.parametrize(
    "after, expected",
    [
        (utc(2027, 1, 4, 6), utc(2027, 1, 4, 8)),  # Monday, before the time
        (utc(2027, 1, 4, 9), utc(2027, 1, 11, 8)),  # Monday, after it
        (utc(2027, 1, 6, 0), utc(2027, 1, 11, 8)),  # Wednesday
    ],
)
def test_next_run_weekly_waits_for_the_weekday(after: datetime, expected: datetime):
    weekly = schedule(frequency="weekly", day_of_week="Monday")

    assert next_run(weekly, after) == expected


def test_next_run_weekday_is_the_local_one():
    """Monday 00:30 in Lagos is still Sunday in UTC."""
    lagos = schedule(
        frequency="weekly",
        day_of_week="Monday",
        scheduled_time=time(0, 30),
        timezone="Africa/Lagos",
    )

    assert next_run(lagos, utc(2027, 1, 1)) == utc(2027, 1, 3, 23, 30)


def test_next_run_keeps_local_time_when_clocks_change():
    london = schedule(scheduled_time=time(8), timezone=LONDON)

    assert next_run(london, utc(2027, 3, 27, 9)) == utc(2027, 3, 28, 7)
    assert next_run(london, utc(2027, 10, 30, 8)) == utc(2027, 10, 31, 8)


def test_next_run_time_skipped_by_clocks_runs_once_just_after():
    """01:30 does not exist on 28 March: the run is at 02:30 local."""
    london = schedule(scheduled_time=time(1, 30), timezone=LONDON)

    skipped = next_run(london, utc(2027, 3, 27, 2))

    assert skipped == utc(2027, 3, 28, 1, 30)
    assert next_run(london, skipped) == utc(2027, 3, 29, 0, 30)


def test_next_run_time_repeated_by_clocks_runs_the_first_time_only():
    """01:30 happens twice on 31 October."""
    london = schedule(scheduled_time=time(1, 30), timezone=LONDON)

    first = next_run(london, utc(2027, 10, 30, 2))

    assert first == utc(2027, 10, 31, 0, 30)
    assert next_run(london, first) == utc(2027, 11, 1, 1, 30)


@pytest.mark.parametrize("at", [time(0), time(1, 30), time(2, 30), time(23, 59)])
@pytest.mark.parametrize("zone", [LONDON, "America/New_York", "Australia/Lord_Howe"])
def test_next_run_over_a_year_runs_exactly_once_each_day(zone: str, at: time):
    daily = schedule(scheduled_time=at, timezone=zone)
    run = next_run(daily, utc(2026, 12, 30))
    days = []
    for _ in range(366):
        days.append(run.astimezone(ZoneInfo(zone)).date())
        daily.last_run_at = run
        run = next_run(daily, run)

    assert days == [days[0] + timedelta(offset) for offset in range(366)]


def test_next_run_already_run_today_waits_for_tomorrow():
    daily = schedule(scheduled_time=time(18), last_run_at=utc(2027, 1, 4, 8))

    assert next_run(daily, utc(2027, 1, 4, 9)) == utc(2027, 1, 5, 18)


def test_next_run_ran_yesterday_can_run_today():
    daily = schedule(scheduled_time=time(18), last_run_at=utc(2027, 1, 3, 18))

    assert next_run(daily, utc(2027, 1, 4, 9)) == utc(2027, 1, 4, 18)
