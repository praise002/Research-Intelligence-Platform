"""The discovery columns (spec 013) can be added, removed and added again."""

from tests.integration.test_migration_keys import AFTER, alembic, database  # noqa: F401

COLUMNS = {"discovery_run", "discovery_requested_at", "website_changed_at"}


async def columns(connect) -> set[str]:
    db = await connect()
    try:
        rows = await db.fetch(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'competitor'"
        )
    finally:
        await db.close()
    return {row[0] for row in rows} & COLUMNS


async def test_discovery_columns_can_be_removed_and_added_again(database):  # noqa: F811
    url, connect = database

    alembic(url, "upgrade", "head")
    assert await columns(connect) == COLUMNS

    alembic(url, "downgrade", AFTER)
    assert await columns(connect) == set()

    alembic(url, "upgrade", "head")
    assert await columns(connect) == COLUMNS
