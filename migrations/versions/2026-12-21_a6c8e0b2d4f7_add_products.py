"""add the user's own products (spec 015.1)

Revision ID: a6c8e0b2d4f7
Revises: f5b7d9e1a3c6
Create Date: 2026-12-21 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c8e0b2d4f7"
down_revision: str | None = "f5b7d9e1a3c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("website", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="product_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name="product_user_id_fkey", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("uuid", name="product_uuid_key"),
        sa.UniqueConstraint("user_id", "name", name="product_user_id_name_key"),
    )
    op.create_index("product_user_id_idx", "product", ["user_id"])


def downgrade() -> None:
    op.drop_table("product")
