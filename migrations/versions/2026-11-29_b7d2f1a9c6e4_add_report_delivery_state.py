"""add report delivery state

Revision ID: b7d2f1a9c6e4
Revises: a4c9e6f3b8d2
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d2f1a9c6e4"
down_revision: str | None = "a4c9e6f3b8d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "report",
        sa.Column(
            "delivery_attempts", sa.Integer(), server_default="0", nullable=False
        ),
    )
    op.add_column(
        "report",
        sa.Column("delivery_lease_until", sa.DateTime(timezone=True), nullable=True),
    )
    # Reports saved before delivery existed are not emailed.


def downgrade() -> None:
    op.drop_column("report", "delivery_lease_until")
    op.drop_column("report", "delivery_attempts")
