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
