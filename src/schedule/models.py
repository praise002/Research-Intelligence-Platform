from datetime import datetime, time
from typing import TYPE_CHECKING, Optional

from sqlalchemy import BigInteger, Boolean, true
from sqlmodel import Column, DateTime, Field, Relationship, func

from src.db.keys import Keyed
from src.schedule.enums import ScheduleFrequency, ScheduleStatus, Weekday

if TYPE_CHECKING:
    from src.auth.models import User


class Schedule(Keyed, table=True):
    """
    A user's research cadence settings. One schedule covers all of that
    user's competitors — a single job researches every competitor on
    the user's list in parallel (Section 2 — staggered jobs).
    updated_at matters here specifically for debugging: if a user pauses
    on Wednesday and asks why Monday's report didn't arrive, this field
    is the audit trail.
    """

    user_id: int = Field(
        sa_type=BigInteger, foreign_key="user.id", unique=True, ondelete="CASCADE"
    )

    user: Optional["User"] = Relationship(
        back_populates="schedule",
    )

    frequency: ScheduleFrequency = Field(
        default=ScheduleFrequency.weekly
    )  # "weekly" | "daily"
    day_of_week: str | None = Field(default=Weekday.monday)  # weekly only
    scheduled_time: time = Field(default=time(8, 0))  # e.g. 08:00
    timezone: str = Field(default="UTC")  # e.g. "Africa/Lagos", "Europe/London"
    # Off until the user turns it on: a run spends credits and sends email (D36).
    status: ScheduleStatus = Field(default=ScheduleStatus.paused)
    # Daily change scans run only while this is on and the schedule is active (spec 018).
    alerts_enabled: bool = Field(
        default=True,
        sa_column=Column(Boolean, nullable=False, server_default=true()),
    )
    # When it is next due, in UTC; null while paused.
    next_run_at: datetime | None = Field(
        default=None,
        index=True,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    last_run_at: datetime | None = Field(  # when it last started research
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )
    updated_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now(),
            nullable=False,
        ),
    )
