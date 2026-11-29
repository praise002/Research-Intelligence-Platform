"""add alert delivery state and scan sources

Revision ID: f8b4d2a6c9e1
Revises: e6a1c3f8b5d2
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "f8b4d2a6c9e1"
down_revision: str | None = "e6a1c3f8b5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "alert",
        sa.Column("source_url", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    )
    op.add_column("alert", sa.Column("job_id", sa.Uuid(), nullable=True))
    # Existing alerts get false, so none of them is ever emailed.
    op.add_column(
        "alert",
        sa.Column(
            "email_pending", sa.Boolean(), server_default="false", nullable=False
        ),
    )
    op.add_column(
        "alert",
        sa.Column(
            "delivery_attempts", sa.Integer(), server_default="0", nullable=False
        ),
    )
    op.add_column(
        "alert",
        sa.Column("delivery_lease_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("alert_job_id_fkey"),
        "alert",
        "job",
        ["job_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("alert_job_id_idx"), "alert", ["job_id"])
    op.create_index(
        "ix_alert_email_pending",
        "alert",
        ["created_at"],
        postgresql_where=sa.text("email_pending"),
    )
    op.create_table(
        "scansource",
        sa.Column("competitor_id", sa.Uuid(), nullable=False),
        sa.Column("url", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("content_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["competitor_id"],
            ["competitor.id"],
            name=op.f("scansource_competitor_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("competitor_id", "url", name=op.f("scansource_pkey")),
    )


def downgrade() -> None:
    op.drop_table("scansource")
    op.drop_index("ix_alert_email_pending", table_name="alert")
    op.drop_index(op.f("alert_job_id_idx"), table_name="alert")
    op.drop_constraint(op.f("alert_job_id_fkey"), "alert", type_="foreignkey")
    for column in (
        "delivery_lease_until",
        "delivery_attempts",
        "email_pending",
        "job_id",
        "source_url",
    ):
        op.drop_column("alert", column)
