"""
Spec 012: the move to integer keys keeps every row, link and UUID, and can be
undone. It runs on a database of its own, with a row in every table.
"""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

ROOT = Path(__file__).resolve().parents[2]
BEFORE, AFTER = "c9e1f3a5b7d2", "d1f3b5a7c9e2"
DATABASE = "keys_migration"
# Parents before children.
TABLES = (
    "user",
    "admin_user",
    "competitor",
    "competitorsource",
    "job",
    "jobcheckpoint",
    "report",
    "feedback",
    "alert",
    "schedule",
    "scansource",
    "audit_log",
    "admin_audit_log",
    "querycacheentry",
    "sourceembedding",
    "monthlyusage",
)
CACHES = ("querycacheentry", "sourceembedding")
NOT_KEYED = (*CACHES, "jobcheckpoint", "scansource", "monthlyusage")
REFERENCES = {
    "competitor": {"user_id": "user"},
    "competitorsource": {"competitor_id": "competitor"},
    "job": {"user_id": "user", "competitor_id": "competitor"},
    "jobcheckpoint": {"job_id": "job"},
    "report": {"user_id": "user", "competitor_id": "competitor", "job_id": "job"},
    "feedback": {"report_id": "report", "user_id": "user"},
    "alert": {"user_id": "user", "competitor_id": "competitor", "job_id": "job"},
    "schedule": {"user_id": "user"},
    "scansource": {"competitor_id": "competitor"},
}
SCHEMA = (
    """SELECT table_name, column_name, udt_name, is_nullable
       FROM information_schema.columns WHERE table_schema = 'public'""",
    """SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)
       FROM pg_constraint WHERE connamespace = 'public'::regnamespace""",
    "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public'",
)


def alembic(url: str, *command: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *command],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": url},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
async def database():
    """A fresh database: its url for alembic and a way to connect to it."""
    server, _ = os.environ["DATABASE_URL"].rsplit("/", 1)
    plain = server.replace("+asyncpg", "")
    admin = await asyncpg.connect(f"{plain}/postgres")
    await admin.execute(f"CREATE DATABASE {DATABASE}")

    async def connect() -> asyncpg.Connection:
        return await asyncpg.connect(f"{plain}/{DATABASE}")

    yield f"{server}/{DATABASE}", connect
    await admin.execute(f"DROP DATABASE {DATABASE} WITH (FORCE)")
    await admin.close()


async def literal(db, data_type: str, udt: str) -> str:
    if udt == "uuid":
        return f"'{uuid4()}'"
    if udt == "vector":
        dimensions = await db.fetchval(
            "SELECT atttypmod FROM pg_attribute "
            "WHERE attrelid = 'sourceembedding'::regclass AND attname = 'embedding'"
        )
        return "'[" + ",".join(["1"] * dimensions) + "]'"
    if data_type == "USER-DEFINED":
        label = await db.fetchval(f"SELECT (enum_range(NULL::{udt}))[1]::text")
        return f"'{label}'"
    if udt.startswith("timestamp"):
        return "now()"
    if udt == "date":
        return "'2026-12-01'"
    if udt == "time":
        return "'09:00'"
    if udt in ("json", "jsonb"):
        return "'{}'"
    if udt == "bool":
        return "false"
    if udt == "_varchar" or udt == "_text":
        return "'{}'"
    if udt.startswith(("int", "float", "numeric")):
        return "1"
    return f"'{uuid4().hex[:8]}'"


async def add_row_to_every_table(db) -> None:
    ids: dict[str, str] = {}
    for table in TABLES:
        columns = await db.fetch(
            "SELECT column_name, data_type, udt_name, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_name = $1",
            table,
        )
        values = {}
        for name, data_type, udt, nullable, default in columns:
            parent = REFERENCES.get(table, {}).get(name)
            if parent:
                values[name] = f"'{ids[parent]}'"
            elif nullable == "NO" and default is None:
                values[name] = await literal(db, data_type, udt)
        if "id" in values:
            ids[table] = values["id"].strip("'")
        names = ", ".join(f'"{name}"' for name in values)
        await db.execute(
            f'INSERT INTO "{table}" ({names}) VALUES ({", ".join(values.values())})'
        )


async def rows(db) -> dict[str, dict]:
    """The one row of every table, without the caches' replaceable ids."""
    found = {}
    for table in TABLES:
        [row] = await db.fetch(f'SELECT * FROM "{table}"')
        found[table] = {
            key: str(value)
            for key, value in row.items()
            if not (key == "id" and table in CACHES)
        }
    return found


async def schema(db) -> list[set]:
    return [{tuple(row) for row in await db.fetch(query)} for query in SCHEMA]


async def assert_audit_is_append_only(db) -> None:
    for table in ("audit_log", "admin_audit_log"):
        for change in (f"UPDATE {table} SET action = 'x'", f"DELETE FROM {table}"):
            with pytest.raises(asyncpg.PostgresError):
                await db.execute(change)


async def test_integer_keys_keep_rows_links_and_uuids_and_can_be_undone(database):
    url, connect = database
    alembic(url, "upgrade", BEFORE)
    db = await connect()
    tables = await db.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    )
    assert {row[0] for row in tables} == {*TABLES, "alembic_version"}
    await add_row_to_every_table(db)
    before, old_schema = await rows(db), await schema(db)
    await db.close()

    alembic(url, "upgrade", AFTER)

    db = await connect()
    after = await rows(db)
    for table in TABLES:
        if table not in NOT_KEYED:
            assert after[table]["uuid"] == before[table]["id"]
            assert after[table]["id"].isdigit()
        for column, parent in REFERENCES.get(table, {}).items():
            assert after[table][column] == after[parent]["id"]
    await assert_audit_is_append_only(db)
    await db.close()

    alembic(url, "downgrade", BEFORE)

    db = await connect()
    assert await rows(db) == before
    assert await schema(db) == old_schema
    await assert_audit_is_append_only(db)
    await db.close()
