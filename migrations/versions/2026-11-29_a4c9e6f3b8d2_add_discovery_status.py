"""add competitor discovery status and attempts

Revision ID: a4c9e6f3b8d2
Revises: f2b8d5a1c7e4
Create Date: 2026-11-29

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4c9e6f3b8d2"
down_revision: Union[str, Sequence[str], None] = "f2b8d5a1c7e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

status = sa.Enum("pending", "discovering", "ready", "failed", name="discoverystatus")


def upgrade() -> None:
    """Upgrade schema."""
    status.create(op.get_bind(), checkfirst=True)
    # Pages of existing competitors were found while they were being added.
    op.add_column(
        "competitor",
        sa.Column("discovery_status", status, nullable=False, server_default="ready"),
    )
    op.add_column(
        "competitor",
        sa.Column(
            "discovery_attempts", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.alter_column("competitor", "discovery_status", server_default=None)
    op.alter_column("competitor", "discovery_attempts", server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("competitor", "discovery_attempts")
    op.drop_column("competitor", "discovery_status")
    status.drop(op.get_bind(), checkfirst=True)
