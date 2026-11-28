from enum import StrEnum


class JobType(StrEnum):
    scheduled = "scheduled"
    on_demand = "on_demand"
    alert_scan = "alert_scan"


class JobStatus(StrEnum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class TriggerSource(StrEnum):
    """How a run was started; the agent maps it to a JobType."""

    api = "api"
    schedule = "schedule"
    alert = "alert"
