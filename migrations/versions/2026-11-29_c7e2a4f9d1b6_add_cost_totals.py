"""add cost totals per job and per month

Revision ID: c7e2a4f9d1b6
Revises: b3f7c1e9d8a4
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e2a4f9d1b6"
down_revision: str | None = "b3f7c1e9d8a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def totals() -> list[sa.Column]:
    """New each call: a column object belongs to one table."""
    columns = {
        "model_calls": sa.Integer(),
        "input_tokens": sa.Integer(),
        "output_tokens": sa.Integer(),
        "cost_usd": sa.Float(),
        "unpriced_calls": sa.Integer(),
        "search_calls": sa.Integer(),
        "firecrawl_credits": sa.Integer(),
    }
    return [
        sa.Column(name, kind, server_default="0", nullable=False)
        for name, kind in columns.items()
    ]


def upgrade() -> None:
    # Jobs run before this keep zero: their cost was only logged.
    for column in totals():
        op.add_column("job", column)
    op.create_table(
        "monthlyusage",
        sa.Column("month", sa.Date(), nullable=False),
        *totals(),
        sa.Column("alerted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("alert_lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("month", name=op.f("monthlyusage_pkey")),
    )


def downgrade() -> None:
    op.drop_table("monthlyusage")
    for column in reversed(totals()):
        op.drop_column("job", column.name)
