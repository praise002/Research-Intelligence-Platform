"""drop user.is_admin; role is the only source of truth

Revision ID: d93e0b6c4a12
Revises: c52a7d1e8f60
Create Date: 2026-11-28

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d93e0b6c4a12"
down_revision: Union[str, Sequence[str], None] = "c52a7d1e8f60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute('UPDATE "user" SET role = \'admin\' WHERE is_admin')
    op.drop_column("user", "is_admin")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "user",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute('UPDATE "user" SET is_admin = true WHERE role = \'admin\'')
