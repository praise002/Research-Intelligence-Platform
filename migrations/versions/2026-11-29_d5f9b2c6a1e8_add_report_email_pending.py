"""add report email pending

Revision ID: d5f9b2c6a1e8
Revises: c3a8e5d1b9f7
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5f9b2c6a1e8"
down_revision: str | None = "c3a8e5d1b9f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing reports get false, so none of them is ever emailed.
    op.add_column(
        "report",
        sa.Column(
            "email_pending", sa.Boolean(), server_default="false", nullable=False
        ),
    )
    op.create_index(
        "ix_report_email_pending",
        "report",
        ["created_at"],
        postgresql_where=sa.text("email_pending"),
    )


def downgrade() -> None:
    op.drop_index("ix_report_email_pending", table_name="report")
    op.drop_column("report", "email_pending")
