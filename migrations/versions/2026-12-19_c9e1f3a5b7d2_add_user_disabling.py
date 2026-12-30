"""let admins disable users

Revision ID: c9e1f3a5b7d2
Revises: b5c8d2e1f4a6
Create Date: 2026-12-19 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e1f3a5b7d2"
down_revision: str | None = "b5c8d2e1f4a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user", sa.Column("disabled_at", sa.DateTime(timezone=True)))
    op.add_column("user", sa.Column("admin_reason", sa.String(500)))


def downgrade() -> None:
    op.drop_column("user", "admin_reason")
    op.drop_column("user", "disabled_at")
