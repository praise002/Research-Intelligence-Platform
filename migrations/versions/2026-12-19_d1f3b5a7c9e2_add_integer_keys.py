"""integer primary keys inside, uuids outside (spec 012)

Every row and uuid is kept. The audit tables are filled by adding a column, which
fires no row trigger, so they stay append-only throughout.

Revision ID: d1f3b5a7c9e2
Revises: c9e1f3a5b7d2
Create Date: 2026-12-19 23:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "d1f3b5a7c9e2"
down_revision: str | None = "c9e1f3a5b7d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tables whose old id becomes the public uuid.
KEYED = (
    "user",
    "admin_user",
    "competitor",
    "competitorsource",
    "job",
    "report",
    "feedback",
    "alert",
    "schedule",
    "audit_log",
    "admin_audit_log",
)
# Their ids are never seen outside the database, so none is kept.
CACHES = ("querycacheentry", "sourceembedding")
# (table, column, parent, on delete, nullable)
REFERENCES = (
    ("competitor", "user_id", "user", "CASCADE", False),
    ("competitorsource", "competitor_id", "competitor", "CASCADE", False),
    ("job", "user_id", "user", "CASCADE", False),
    ("job", "competitor_id", "competitor", "CASCADE", False),
    ("jobcheckpoint", "job_id", "job", "CASCADE", False),
    ("report", "user_id", "user", "CASCADE", False),
    ("report", "competitor_id", "competitor", "CASCADE", False),
    ("report", "job_id", "job", "SET NULL", True),
    ("feedback", "report_id", "report", "CASCADE", False),
    ("feedback", "user_id", "user", "CASCADE", False),
    ("alert", "user_id", "user", "CASCADE", False),
    ("alert", "competitor_id", "competitor", "CASCADE", False),
    ("alert", "job_id", "job", "SET NULL", True),
    ("schedule", "user_id", "user", "CASCADE", False),
    ("scansource", "competitor_id", "competitor", "CASCADE", False),
)
# Constraints and indexes that go when a referencing column is dropped.
PRIMARY_KEYS = (
    ("jobcheckpoint", ["job_id"]),
    ("scansource", ["competitor_id", "url_hash"]),
)
UNIQUE = (
    ("competitor", ["user_id", "name"], "competitor_user_id_name_key"),
    ("schedule", ["user_id"], "schedule_user_id_key"),
    ("report", ["job_id"], "report_job_id_key"),
    ("feedback", ["report_id"], "feedback_report_id_key"),
)
INDEXES = (
    ("competitor", "user_id"),
    ("competitorsource", "competitor_id"),
    ("job", "user_id"),
    ("job", "competitor_id"),
    ("report", "user_id"),
    ("report", "competitor_id"),
    ("feedback", "user_id"),
    ("alert", "user_id"),
    ("alert", "competitor_id"),
    ("alert", "job_id"),
)


def _drop_foreign_keys() -> None:
    for table, column, *_ in REFERENCES:
        op.drop_constraint(f"{table}_{column}_fkey", table, type_="foreignkey")


def _move_references(parent_from: str, parent_to: str, column_type: str) -> None:
    """Points every reference at the parent's `parent_to` instead."""
    for table, column, parent, _, nullable in REFERENCES:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN moved {column_type}')
        op.execute(
            f'UPDATE "{table}" SET moved = parent."{parent_to}" '
            f'FROM "{parent}" AS parent '
            f'WHERE "{table}".{column} = parent."{parent_from}"'
        )
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN {column}')
        op.execute(f'ALTER TABLE "{table}" RENAME COLUMN moved TO {column}')
        if not nullable:
            op.alter_column(table, column, nullable=False)


def _restore_constraints() -> None:
    for table, columns in PRIMARY_KEYS:
        op.create_primary_key(f"{table}_pkey", table, columns)
    for table, columns, name in UNIQUE:
        op.create_unique_constraint(name, table, columns)
    for table, column in INDEXES:
        op.create_index(f"{table}_{column}_idx", table, [column])
    for table, column, parent, on_delete, _ in REFERENCES:
        op.create_foreign_key(
            f"{table}_{column}_fkey",
            table,
            parent,
            [column],
            ["id"],
            ondelete=on_delete,
        )


def upgrade() -> None:
    _drop_foreign_keys()
    for table in KEYED:
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.execute(f'ALTER TABLE "{table}" RENAME COLUMN id TO uuid')
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN id BIGSERIAL')
        op.create_primary_key(f"{table}_pkey", table, ["id"])
        op.create_unique_constraint(f"{table}_uuid_key", table, ["uuid"])
    for table in CACHES:
        op.execute(f"ALTER TABLE {table} DROP COLUMN id")
        op.execute(f"ALTER TABLE {table} ADD COLUMN id BIGSERIAL")
        op.create_primary_key(f"{table}_pkey", table, ["id"])
    _move_references("uuid", "id", "BIGINT")
    _restore_constraints()


def downgrade() -> None:
    _drop_foreign_keys()
    _move_references("id", "uuid", "UUID")
    for table in KEYED:
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.drop_constraint(f"{table}_uuid_key", table, type_="unique")
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN id')
        op.execute(f'ALTER TABLE "{table}" RENAME COLUMN uuid TO id')
        op.create_primary_key(f"{table}_pkey", table, ["id"])
    for table in CACHES:
        op.execute(f"ALTER TABLE {table} DROP COLUMN id")
        op.execute(
            f"ALTER TABLE {table} "
            "ADD COLUMN id UUID NOT NULL DEFAULT gen_random_uuid()"
        )
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id DROP DEFAULT")
        op.create_primary_key(f"{table}_pkey", table, ["id"])
    _restore_constraints()
