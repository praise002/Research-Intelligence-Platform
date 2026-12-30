"""add cancelled job status

Revision ID: a9d5e3b7c2f4
Revises: f8b4d2a6c9e1
Create Date: 2026-11-29

"""

from collections.abc import Sequence

from alembic import op

revision: str = "a9d5e3b7c2f4"
down_revision: str | None = "f8b4d2a6c9e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE jobstatus ADD VALUE IF NOT EXISTS 'cancelled'")


def downgrade() -> None:
    # Postgres cannot remove a value, so the type is made again without it.
    # Cancelled jobs become failed, the nearest of the old statuses.
    op.execute("UPDATE job SET status = 'failed' WHERE status = 'cancelled'")
    op.execute("ALTER TYPE jobstatus RENAME TO jobstatus_old")
    op.execute(
        "CREATE TYPE jobstatus AS ENUM ('pending', 'running', 'completed', 'failed')"
    )
    op.execute(
        "ALTER TABLE job ALTER COLUMN status TYPE jobstatus "
        "USING status::text::jobstatus"
    )
    op.execute("DROP TYPE jobstatus_old")
