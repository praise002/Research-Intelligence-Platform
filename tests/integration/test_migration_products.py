"""The product table (spec 015) can be removed and created again."""

from tests.integration.test_migration_keys import AFTER, alembic, database  # noqa: F401


async def has_table(connect) -> bool:
    db = await connect()
    try:
        row = await db.fetchrow("SELECT to_regclass('public.product')")
    finally:
        await db.close()
    return row[0] is not None


async def test_product_table_can_be_removed_and_created_again(database):  # noqa: F811
    url, connect = database

    alembic(url, "upgrade", "head")
    assert await has_table(connect)

    alembic(url, "downgrade", AFTER)
    assert not await has_table(connect)

    alembic(url, "upgrade", "head")
    assert await has_table(connect)
