"""schedule.alerts_enabled (spec 018)

Alerts can be switched off while scheduled reports go on. Existing schedules
keep alerts on.

Revision ID: c8e0a2b4d6f9
Revises: b7d9f1c3e5a8
Create Date: 2026-12-25 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8e0a2b4d6f9"
down_revision: str | None = "b7d9f1c3e5a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "schedule",
        sa.Column(
            "alerts_enabled", sa.Boolean(), server_default=sa.true(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("schedule", "alerts_enabled")
