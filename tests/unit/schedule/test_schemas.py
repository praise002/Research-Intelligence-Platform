from datetime import datetime, time, timezone
from uuid import uuid4

from src.db.models import Schedule
from src.schedule.schemas import ScheduleRead, ScheduleUpdate


def test_schedule_update_parses_scheduled_time():
    assert ScheduleUpdate(scheduled_time="08:30").scheduled_time == time(8, 30)


def test_schedule_read_builds_from_model():
    """R-04: the schema field was `time`, which the table does not have."""
    now = datetime.now(timezone.utc)
    schedule = Schedule(user_id=uuid4(), created_at=now, updated_at=now)

    result = ScheduleRead.model_validate(schedule)

    assert result.scheduled_time == time(8, 0)
