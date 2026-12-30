"""rename job task id for the queue

Revision ID: c52a7d1e8f60
Revises: b81f4c2a9d37
Create Date: 2026-11-28

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c52a7d1e8f60"
down_revision: Union[str, Sequence[str], None] = "b81f4c2a9d37"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("job", "celery_task_id", new_column_name="queue_message_id")


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("job", "queue_message_id", new_column_name="celery_task_id")
