"""add pgvector, source embeddings and the similar-query cache

Revision ID: e17a4c92b3f5
Revises: d93e0b6c4a12
Create Date: 2026-11-28

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e17a4c92b3f5"
down_revision: Union[str, Sequence[str], None] = "d93e0b6c4a12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "sourceembedding",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="sourceembedding_pkey"),
    )
    op.create_index("sourceembedding_run_id_idx", "sourceembedding", ["run_id"])
    op.create_table(
        "querycacheentry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("params", sa.String(), nullable=False),
        sa.Column("query", sa.String(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column("results", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="querycacheentry_pkey"),
    )
    op.create_index("querycacheentry_scope_idx", "querycacheentry", ["scope"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("querycacheentry_scope_idx", table_name="querycacheentry")
    op.drop_table("querycacheentry")
    op.drop_index("sourceembedding_run_id_idx", table_name="sourceembedding")
    op.drop_table("sourceembedding")
    op.execute("DROP EXTENSION IF EXISTS vector")
