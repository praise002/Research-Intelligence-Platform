"""The messages carried by the queue."""

from uuid import UUID

from pydantic import BaseModel, Field


class ResearchStepMessage(BaseModel):
    """Run one step of a research job."""

    job_id: UUID
    sequence: int = Field(ge=0)  # which step of the job this message asks for


class DiscoveryMessage(BaseModel):
    """Find the pages of a competitor."""

    competitor_id: UUID
    # Which search this is. A message queued before searches were numbered has none.
    run: int = 0


class ReportDeliveryMessage(BaseModel):
    """Email a finished report to its owner."""

    report_id: UUID


class AlertDeliveryMessage(BaseModel):
    """Email an alert to its owner."""

    alert_id: UUID


class ReportSweepMessage(BaseModel):
    """
    Queue the report and alert emails that were left behind, and send a due cost
    alert. Sent on a timer, empty.
    """


class ScheduleDispatchMessage(BaseModel):
    """Start the research that schedules are due for. Sent on a timer, empty."""


class RetentionMessage(BaseModel):
    """
    Remove expired data and erase accounts whose grace period is over. Sent on a
    timer, empty.
    """
