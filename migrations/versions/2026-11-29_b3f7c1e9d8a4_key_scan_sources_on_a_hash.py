"""key scan sources on a hash of the address

Revision ID: b3f7c1e9d8a4
Revises: a9d5e3b7c2f4
Create Date: 2026-11-29

"""

from collections.abc import Sequence

from alembic import op

revision: str = "b3f7c1e9d8a4"
down_revision: str | None = "a9d5e3b7c2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The rows only save a scan from judging a source again, so they are dropped
# rather than converted, both ways.


def upgrade() -> None:
    op.execute("DELETE FROM scansource")
    op.alter_column("scansource", "url", new_column_name="url_hash")


def downgrade() -> None:
    op.execute("DELETE FROM scansource")
    op.alter_column("scansource", "url_hash", new_column_name="url")
