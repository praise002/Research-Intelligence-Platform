"""add user.deletion_requested_at

Revision ID: d1f8b3a6c5e2
Revises: c7e2a4f9d1b6
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1f8b3a6c5e2"
down_revision: str | None = "c7e2a4f9d1b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        op.f("user_deletion_requested_at_idx"), "user", ["deletion_requested_at"]
    )


def downgrade() -> None:
    # Accounts waiting to be erased stay disabled and are no longer erased.
    op.drop_index(op.f("user_deletion_requested_at_idx"), table_name="user")
    op.drop_column("user", "deletion_requested_at")
