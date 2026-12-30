from enum import StrEnum


class ReportStatus(StrEnum):
    pending = "pending"
    completed = "completed"
    failed = "failed"


class DeliveryStatus(StrEnum):
    """What the report's email has come to; worked out, not stored."""

    sent = "sent"
    pending = "pending"  # being sent, or waiting to be
    not_sent = "not_sent"  # given up on, or saved before email delivery existed
