"""add report search index

Revision ID: c3a8e5d1b9f7
Revises: b7d2f1a9c6e4
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3a8e5d1b9f7"
down_revision: str | None = "b7d2f1a9c6e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_report_content_search",
        "report",
        [sa.text("to_tsvector('english', content)")],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_report_content_search", table_name="report")
