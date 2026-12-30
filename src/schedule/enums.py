from enum import StrEnum


class ScheduleFrequency(StrEnum):
    weekly = "weekly"
    daily = "daily"


class Weekday(StrEnum):
    monday = "Monday"
    tuesday = "Tuesday"
    wednesday = "Wednesday"
    thursday = "Thursday"
    friday = "Friday"
    saturday = "Saturday"
    sunday = "Sunday"


class ScheduleStatus(StrEnum):
    active = "active"
    paused = "paused"
