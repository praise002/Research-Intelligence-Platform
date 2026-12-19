"""add audit logs

Revision ID: b5c8d2e1f4a6
Revises: a4b7c1d9e2f3
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b5c8d2e1f4a6"
down_revision: str | None = "a4b7c1d9e2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("audit_log", "admin_audit_log")

# The one update allowed removes identity from a row and changes nothing else.
# A row may be deleted once it is 2 years old.
GUARD = """
CREATE FUNCTION audit_log_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    identity text[] := ARRAY['actor_email', 'ip', 'user_agent'];
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF to_jsonb(NEW) - identity = to_jsonb(OLD) - identity
           AND to_jsonb(NEW) ->> 'actor_email' IS NULL
           AND to_jsonb(NEW) ->> 'ip' IS NULL
           AND to_jsonb(NEW) ->> 'user_agent' IS NULL
        THEN
            RETURN NEW;
        END IF;
    ELSIF TG_OP = 'DELETE' THEN
        IF OLD.created_at < now() - interval '2 years' THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$$
"""


def _columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_email", sa.String(255), nullable=True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("target_type", sa.String(50), nullable=True),
        sa.Column("target_id", sa.Uuid(), nullable=True),
        sa.Column(
            "changed_fields",
            postgresql.ARRAY(sa.String()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "audit_log",
        *_columns(),
        sa.PrimaryKeyConstraint("id", name="audit_log_pkey"),
    )
    op.create_table(
        "admin_audit_log",
        *_columns(),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.PrimaryKeyConstraint("id", name="admin_audit_log_pkey"),
    )
    op.execute(GUARD)
    for table in TABLES:
        op.create_index(f"{table}_actor_id_idx", table, ["actor_id"])
        op.create_index(f"{table}_created_at_idx", table, ["created_at"])
        op.execute(
            f"CREATE TRIGGER {table}_guard BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION audit_log_guard()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION audit_log_guard()"
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table)
    op.execute("DROP FUNCTION audit_log_guard()")
