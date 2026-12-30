from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from src.alerts.enums import SignalType
from src.competitors.schemas import CompetitorSummary
from src.schemas import PublicId

SUMMARY_CHARS = 120


class AlertRead(BaseModel):
    """GET /alerts/{id}: one alert in full."""

    id: PublicId
    signal_type: SignalType
    content: str
    source_url: str | None  # where the change was read
    created_at: datetime
    delivered_at: datetime | None  # when it was emailed
    competitor: CompetitorSummary

    model_config = ConfigDict(from_attributes=True)


class AlertSummary(AlertRead):
    """GET /alerts: as AlertRead, with long content shortened."""

    @field_validator("content")
    @classmethod
    def shorten(cls, value: str) -> str:
        if len(value) <= SUMMARY_CHARS:
            return value
        return value[: SUMMARY_CHARS - 1].rstrip() + "…"
