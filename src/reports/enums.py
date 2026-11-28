from enum import StrEnum


class ReportStatus(StrEnum):
    pending = "pending"
    completed = "completed"
    failed = "failed"
