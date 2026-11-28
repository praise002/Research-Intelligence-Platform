from enum import StrEnum


class ScheduleFrequency(StrEnum):
    weekly = "weekly"
    daily = "daily"


class ScheduleStatus(StrEnum):
    active = "active"
    paused = "paused"
