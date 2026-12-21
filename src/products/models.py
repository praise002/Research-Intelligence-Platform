from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import BigInteger, UniqueConstraint
from sqlmodel import Column, DateTime, Field, Relationship, func

from src.auth.models import User
from src.db.keys import Keyed

if TYPE_CHECKING:
    from src.competitors.models import Competitor

PRODUCT_NAME_CONSTRAINT = "product_user_id_name_key"


class Product(Keyed, table=True):
    """One of the user's own products. Competitors are tracked against it."""

    __table_args__ = (
        UniqueConstraint("user_id", "name", name=PRODUCT_NAME_CONSTRAINT),
    )

    user_id: int = Field(
        sa_type=BigInteger, foreign_key="user.id", index=True, ondelete="CASCADE"
    )
    user: Optional["User"] = Relationship(back_populates="products")

    name: str = Field(min_length=1, max_length=50)  # e.g. "SupportIQ"
    website: str | None = Field(default=None)  # a public address, checked on save
    description: str | None = Field(default=None, max_length=1000)

    # Competitors tracked against this product. Deleting a product through the
    # route is refused while it has any; this lets an account's erasure delete
    # both in the right order.
    competitors: list["Competitor"] | None = Relationship(
        back_populates="product",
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
