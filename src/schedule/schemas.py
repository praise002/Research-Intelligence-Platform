from datetime import datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from src.research.enums import JobStatus
from src.schedule.enums import ScheduleFrequency, ScheduleStatus, Weekday
from src.schedule.pipes import known_timezones


class ScheduleUpdate(BaseModel):
    """
    PATCH /schedule. A field may be left out, but none can be set to null.
    The rule that a daily schedule has no weekday needs the saved schedule too,
    so the service checks it.
    """

    frequency: ScheduleFrequency | None = None
    day_of_week: Weekday | None = None
    scheduled_time: time | None = None  # local to `timezone`, to the minute
    timezone: str | None = None
    status: ScheduleStatus | None = None  # pause / resume
    alerts_enabled: bool | None = None  # daily change scans on / off

    @field_validator("*", mode="before")
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Cannot be null")
        return value

    @field_validator("scheduled_time")
    @classmethod
    def require_local_minutes(cls, value: time) -> time:
        if value.tzinfo or value.second or value.microsecond:
            raise ValueError("Use HH:MM, with the zone given in timezone")
        return value

    @field_validator("timezone")
    @classmethod
    def require_known_timezone(cls, value: str) -> str:
        if value not in known_timezones():
            raise ValueError("Unknown time zone; use a name such as Africa/Lagos")
        return value


class ScheduleRead(BaseModel):
    """The timestamps are null while the user has never saved a schedule."""

    frequency: ScheduleFrequency
    day_of_week: Weekday | None
    scheduled_time: time
    timezone: str
    status: ScheduleStatus
    alerts_enabled: bool
    created_at: datetime | None
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class ScheduleRunResponse(BaseModel):
    """POST /schedule/run-now: one job per competitor that could be queued."""

    job_ids: list[UUID]
    status: JobStatus = JobStatus.pending
