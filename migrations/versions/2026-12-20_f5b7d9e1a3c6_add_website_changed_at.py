"""remember when a competitor's website last changed (spec 013)

Revision ID: f5b7d9e1a3c6
Revises: e3a5c7d9f1b4
Create Date: 2026-12-20 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f5b7d9e1a3c6"
down_revision: str | None = "e3a5c7d9f1b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "competitor",
        sa.Column("website_changed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("competitor", "website_changed_at")
