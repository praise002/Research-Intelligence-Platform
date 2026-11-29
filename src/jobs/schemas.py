"""The messages carried by the queue."""

from uuid import UUID

from pydantic import BaseModel, Field


class ResearchStepMessage(BaseModel):
    """Run one step of a research job."""

    job_id: UUID
    sequence: int = Field(ge=0)  # which step of the job this message asks for


class DiscoveryMessage(BaseModel):
    """Find the pages of a new competitor."""

    competitor_id: UUID


class ReportDeliveryMessage(BaseModel):
    """Email a finished report to its owner."""

    report_id: UUID


class ReportSweepMessage(BaseModel):
    """Queue the reports whose email was left behind. Sent on a timer, empty."""
