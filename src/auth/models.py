from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from pydantic import EmailStr
from sqlalchemy import Column, DateTime, String, func
from sqlmodel import Field, Relationship

from src.auth.enums import UserPlan
from src.db.keys import Keyed

if TYPE_CHECKING:
    from src.alerts.models import Alert
    from src.competitors.models import Competitor
    from src.products.models import Product
    from src.reports.models import Feedback, Report
    from src.research.models import Job
    from src.schedule.models import Schedule


def get_datetime_utc() -> datetime:
    return datetime.now(timezone.utc)


class User(Keyed, table=True):
    first_name: str = Field(max_length=50, min_length=1)
    # Empty when the identity provider gives no family name.
    last_name: str = Field(max_length=50)
    company: str | None = Field(default=None, max_length=50)
    email: EmailStr = Field(unique=True, max_length=255)
    google_id: str | None = Field(
        sa_column=Column(String(50), unique=True), default=None
    )
    auth_provider: str | None = Field(max_length=50, default=None, nullable=True)
    is_active: bool = True
    # None for an account that only signs in with Google.
    password_hash: str | None = Field(default=None, max_length=255)
    is_email_verified: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    plan: UserPlan = Field(default=UserPlan.free)
    # Set while an account waits to be erased; signing in again clears it.
    deletion_requested_at: datetime | None = Field(
        default=None,
        index=True,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )

    # Set by an admin (spec 010). The reason is theirs, not the user's data.
    disabled_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    admin_reason: str | None = Field(default=None, max_length=500)

    # one-to-many — cascade lives here, on the "one" side
    products: list["Product"] | None = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    competitors: list["Competitor"] | None = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    reports: list["Report"] | None = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    feedback: list["Feedback"] | None = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    alerts: list["Alert"] | None = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    jobs: list["Job"] | None = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    schedule: Optional["Schedule"] = Relationship(
        back_populates="user",
        sa_relationship_kwargs={
            "cascade": "all, delete-orphan",
            "uselist": False,
        },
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

    @property
    def is_disabled(self) -> bool:
        """By an admin. An account only waiting to be erased is not."""
        # Inactive with no deletion waiting was disabled by hand, before disabled_at.
        return self.disabled_at is not None or (
            not self.is_active and self.deletion_requested_at is None
        )

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def __repr__(self):
        return self.full_name
