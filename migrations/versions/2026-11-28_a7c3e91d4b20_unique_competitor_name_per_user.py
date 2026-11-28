"""unique competitor name per user

Fails if a user already has two competitors with the same name. Find them with:
    SELECT user_id, name, count(*) FROM competitor GROUP BY 1, 2 HAVING count(*) > 1;

Revision ID: a7c3e91d4b20
Revises: 5bf881552f4e
Create Date: 2026-11-28

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c3e91d4b20"
down_revision: Union[str, Sequence[str], None] = "5bf881552f4e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_unique_constraint(
        "competitor_user_id_name_key", "competitor", ["user_id", "name"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("competitor_user_id_name_key", "competitor", type_="unique")
