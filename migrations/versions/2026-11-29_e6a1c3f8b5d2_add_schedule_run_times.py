"""add schedule run times and checkpoint release time

Revision ID: e6a1c3f8b5d2
Revises: d5f9b2c6a1e8
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e6a1c3f8b5d2"
down_revision: str | None = "d5f9b2c6a1e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # An active schedule without a next run is given one by the first dispatch.
    for column in ("next_run_at", "last_run_at"):
        op.add_column(
            "schedule", sa.Column(column, sa.DateTime(timezone=True), nullable=True)
        )
    op.create_index(op.f("schedule_next_run_at_idx"), "schedule", ["next_run_at"])
    op.add_column(
        "jobcheckpoint",
        sa.Column("release_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobcheckpoint", "release_at")
    op.drop_index(op.f("schedule_next_run_at_idx"), table_name="schedule")
    op.drop_column("schedule", "last_run_at")
    op.drop_column("schedule", "next_run_at")
