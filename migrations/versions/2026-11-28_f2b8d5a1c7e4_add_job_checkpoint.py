"""add research job checkpoints and link reports to their job

Revision ID: f2b8d5a1c7e4
Revises: e17a4c92b3f5
Create Date: 2026-11-28

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f2b8d5a1c7e4"
down_revision: Union[str, Sequence[str], None] = "e17a4c92b3f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "jobcheckpoint",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("step", sa.String(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("published", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job.id"],
            name=op.f("jobcheckpoint_job_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("job_id", name=op.f("jobcheckpoint_pkey")),
    )
    op.add_column("report", sa.Column("job_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(op.f("report_job_id_key"), "report", ["job_id"])
    op.create_foreign_key(
        op.f("report_job_id_fkey"),
        "report",
        "job",
        ["job_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("report_job_id_fkey"), "report", type_="foreignkey")
    op.drop_constraint(op.f("report_job_id_key"), "report", type_="unique")
    op.drop_column("report", "job_id")
    op.drop_table("jobcheckpoint")
