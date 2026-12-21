from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import BigInteger, UniqueConstraint, select
from sqlalchemy.orm import column_property
from sqlmodel import Column, DateTime, Field, Relationship, func

from src.auth.models import User
from src.competitors.enums import DiscoveryStatus, SourceType
from src.db.keys import Keyed, public_id_of
from src.products.models import Product

if TYPE_CHECKING:
    from src.alerts.models import Alert
    from src.reports.models import Report
    from src.research.models import Job


COMPETITOR_NAME_CONSTRAINT = "competitor_product_id_name_key"


class Competitor(Keyed, table=True):
    """A competitor the user has added to track. One user can add many."""

    __table_args__ = (
        UniqueConstraint("product_id", "name", name=COMPETITOR_NAME_CONSTRAINT),
    )

    user_id: int = Field(
        sa_type=BigInteger, foreign_key="user.id", index=True, ondelete="CASCADE"
    )
    # many-side — no cascade kwarg here; cascade lives on User.competitors
    user: Optional["User"] = Relationship(back_populates="competitors")

    # The product this competitor is tracked against, for good (spec 015).
    # No ondelete: a product with competitors is refused, never cascaded.
    product_id: int = Field(sa_type=BigInteger, foreign_key="product.id", index=True)

    product: Optional["Product"] = Relationship(back_populates="competitors")

    name: str = Field(min_length=1, max_length=50)  # e.g. "Grey"
    main_url: str = Field(
        min_length=1
    )  # e.g. "grey.com" — provided by user at onboarding

    discovery_status: DiscoveryStatus = Field(default=DiscoveryStatus.pending)
    discovery_attempts: int = 0  # deliveries that started discovery
    # The latest search asked for. A queued message carries its number, and one
    # of an earlier search changes nothing (R-DIS-11).
    discovery_run: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    discovery_requested_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    # When main_url last moved to another website. Reports of research asked for
    # before it describe the old one (R-DIS-10).
    website_changed_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )

    competitor_sources: list["CompetitorSource"] | None = Relationship(
        back_populates="competitor",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    reports: list["Report"] | None = Relationship(
        back_populates="competitor",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    alerts: list["Alert"] | None = Relationship(
        back_populates="competitor",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    jobs: list["Job"] | None = Relationship(
        back_populates="competitor",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


class CompetitorSource(Keyed, table=True):
    """
    A specific page discovered for a competitor — e.g. "grey.com/pricing".
    Populated by the sub-URL discovery service (Phase 6.3) after a
    competitor is added.
    """

    competitor_id: int = Field(
        sa_type=BigInteger, foreign_key="competitor.id", index=True, ondelete="CASCADE"
    )
    competitor: Optional["Competitor"] = Relationship(
        back_populates="competitor_sources"
    )
    url: str
    source_type: SourceType  # "website" | "social" | "news" | "review"
    last_scraped_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )  # set after each successful scrape

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


Competitor.user_uuid = public_id_of(User, Competitor, "user_id")
Competitor.product_uuid = public_id_of(Product, Competitor, "product_id")
Competitor.product_name = column_property(
    select(Product.__table__.c.name)
    .where(Product.__table__.c.id == Competitor.__table__.c.product_id)
    .correlate_except(Product.__table__)
    .scalar_subquery()
)
