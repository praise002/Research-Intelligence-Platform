from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import BigInteger, Index, text
from sqlmodel import Column, DateTime, Field, Relationship, func

from src.alerts.enums import SignalType
from src.db.base import SQLModel
from src.db.keys import Keyed, public_id_of
from src.research.models import Job

if TYPE_CHECKING:
    from src.auth.models import User
    from src.competitors.models import Competitor


class Alert(Keyed, table=True):
    """
    An important change an alert scan found for one competitor, such as a new
    price. It is emailed once.
    """

    # The few alerts still to be emailed, which the sweep looks for.
    __table_args__ = (
        Index(
            "ix_alert_email_pending",
            "created_at",
            postgresql_where=text("email_pending"),
        ),
    )

    user_id: int = Field(
        sa_type=BigInteger, foreign_key="user.id", index=True, ondelete="CASCADE"
    )
    user: Optional["User"] = Relationship(back_populates="alerts")

    competitor_id: int = Field(
        sa_type=BigInteger, foreign_key="competitor.id", index=True, ondelete="CASCADE"
    )
    competitor: Optional["Competitor"] = Relationship(back_populates="alerts")

    signal_type: SignalType  # "pricing" | "feature" | "news" | "social"
    content: str  # short summary of what changed
    source_url: str | None = None  # where the change was read
    # The scan that found it.
    job_id: int | None = Field(
        default=None,
        sa_type=BigInteger,
        foreign_key="job.id",
        index=True,
        ondelete="SET NULL",
    )
    # True from when the scan saves the alert until its email is sent or given up.
    email_pending: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    # How often the email was tried, and until when one delivery owns it.
    delivery_attempts: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    delivery_lease_until: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    delivered_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )  # set when the alert email is sent
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


class ScanSource(SQLModel, table=True):
    """
    What a source said when it was last judged, so that an unchanged one is not
    judged again.
    """

    competitor_id: int = Field(
        sa_type=BigInteger,
        foreign_key="competitor.id",
        primary_key=True,
        ondelete="CASCADE",
    )
    url_hash: str = Field(primary_key=True)  # see alerts/pipes.address_key
    content_hash: str
    seen_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True), server_default=func.now(), nullable=False
        ),
    )


Alert.job_uuid = public_id_of(Job, Alert, "job_id")
