"""number the searches for a competitor's pages (spec 013)

A search number lets a queued message of an earlier search be ignored, and the
time of the request lets a lost search be asked for again.

Revision ID: e3a5c7d9f1b4
Revises: d1f3b5a7c9e2
Create Date: 2026-12-20 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e3a5c7d9f1b4"
down_revision: str | None = "d1f3b5a7c9e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "competitor",
        sa.Column("discovery_run", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "competitor",
        sa.Column("discovery_requested_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("competitor", "discovery_requested_at")
    op.drop_column("competitor", "discovery_run")
