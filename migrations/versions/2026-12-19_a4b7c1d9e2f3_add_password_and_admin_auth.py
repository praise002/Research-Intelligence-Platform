"""add password sign-in and admin accounts

Revision ID: a4b7c1d9e2f3
Revises: d1f8b3a6c5e2
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "a4b7c1d9e2f3"
down_revision: str | None = "d1f8b3a6c5e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

user_role = sa.Enum("user", "admin", name="userrole")


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column(
            "password_hash", sqlmodel.sql.sqltypes.AutoString(255), nullable=True
        ),
    )
    op.add_column(
        "user",
        sa.Column(
            "is_email_verified", sa.Boolean(), server_default="false", nullable=False
        ),
    )
    # Every existing account came from Google.
    op.execute('UPDATE "user" SET is_email_verified = true WHERE google_id IS NOT NULL')
    op.drop_column("user", "role")
    user_role.drop(op.get_bind(), checkfirst=True)

    op.create_table(
        "admin_user",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sqlmodel.sql.sqltypes.AutoString(255), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(100), nullable=False),
        sa.Column(
            "password_hash", sqlmodel.sql.sqltypes.AutoString(255), nullable=False
        ),
        sa.Column("is_superuser", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("admin_user_pkey")),
        sa.UniqueConstraint("email", name=op.f("admin_user_email_key")),
    )


def downgrade() -> None:
    # Admin accounts and passwords are lost; every user comes back as "user".
    op.drop_table("admin_user")
    user_role.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "user", sa.Column("role", user_role, server_default="user", nullable=False)
    )
    op.alter_column("user", "role", server_default=None)
    op.drop_column("user", "is_email_verified")
    op.drop_column("user", "password_hash")
