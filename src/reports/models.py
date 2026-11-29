import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Index, text
from sqlmodel import Column, DateTime, Field, Relationship, func

from src.db.base import SQLModel
from src.reports.enums import ReportStatus

if TYPE_CHECKING:
    from src.auth.models import User
    from src.competitors.models import Competitor


# One rating per report; the database decides when two requests arrive together.
FEEDBACK_REPORT_CONSTRAINT = "feedback_report_id_key"
FEEDBACK_REPORT_FOREIGN_KEY = "feedback_report_id_fkey"


class Report(SQLModel, table=True):
    """
    A generated competitive intelligence report for one competitor.

    quality_score: internal score from the evaluator model, empty if the report
    could not be graded. Never shown to the user. A low score has the report
    rewritten; one still below the bar is delivered with a warning (D25).
    """

    # Full-text search. A query must use this exact expression to use the index.
    __table_args__ = (
        Index(
            "ix_report_content_search",
            text("to_tsvector('english', content)"),
            postgresql_using="gin",
        ),
        # The few reports still to be emailed, which the sweep looks for.
        Index(
            "ix_report_email_pending",
            "created_at",
            postgresql_where=text("email_pending"),
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)

    user_id: uuid.UUID = Field(foreign_key="user.id", index=True, ondelete="CASCADE")
    # many-side — no cascade kwarg; cascade lives on User.reports
    user: Optional["User"] = Relationship(back_populates="reports")

    competitor_id: uuid.UUID = Field(
        foreign_key="competitor.id", index=True, ondelete="CASCADE"
    )
    # many-side — no cascade kwarg; cascade lives on Competitor.reports
    competitor: Optional["Competitor"] = Relationship(back_populates="reports")

    # The run that wrote it; one report per job, however often a step is delivered.
    job_id: uuid.UUID | None = Field(
        default=None, foreign_key="job.id", unique=True, ondelete="SET NULL"
    )

    content: str  # full report in markdown — SWOT, trends, executive summary
    quality_score: float | None = None
    sources_count: int = Field(default=0)
    status: ReportStatus = Field(default=ReportStatus.pending)

    # one-to-one — cascade lives here, since Report is the "owning" side
    feedback: Optional["Feedback"] = Relationship(
        back_populates="report",
        sa_relationship_kwargs={"cascade": "all, delete-orphan", "uselist": False},
    )

    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )
    delivered_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    # True from when research saves the report until its email is sent or given up.
    email_pending: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    # How often the email was tried, and until when one delivery owns it.
    delivery_attempts: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    delivery_lease_until: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )


class Feedback(SQLModel, table=True):
    """
    User-submitted star rating on a report. One feedback per report: a second
    one is refused with FeedbackAlreadyExists.
    """

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    report_id: uuid.UUID = Field(
        foreign_key="report.id", unique=True, ondelete="CASCADE"
    )
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True, ondelete="CASCADE")
    rating: int = Field(ge=1, le=5)  # 1-5 stars
    comment: str | None = None  # optional — "what did we miss?"

    report: Optional["Report"] = Relationship(back_populates="feedback")
    user: Optional["User"] = Relationship(back_populates="feedback")

    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )
