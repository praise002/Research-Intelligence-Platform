"""
Spec 015.2: competitors move under products. Each user who had competitors gets
one product, named from their company, and every competitor is attached to it.
"""

from uuid import uuid4

from tests.integration.test_migration_keys import alembic, database  # noqa: F401

BEFORE = "a6c8e0b2d4f7"


async def add_users(db, company: str | None, competitors: int = 1) -> None:
    """Two users, one of whom has competitors: the one with `company`."""
    for number, (email, owned) in enumerate(
        (("ada@example.com", competitors), ("nobody@example.com", 0))
    ):
        user_id = await db.fetchval(
            'INSERT INTO "user" (uuid, first_name, last_name, email, is_active, '
            "plan, company) VALUES ($1, 'A', 'B', $2, true, 'free', $3) RETURNING id",
            uuid4(),
            email,
            company if number == 0 else None,
        )
        for index in range(owned):
            await db.execute(
                "INSERT INTO competitor (uuid, user_id, name, main_url, "
                "discovery_status, discovery_attempts) "
                f"VALUES ($1, $2, 'Rival {index}', 'https://r{index}.example', "
                "'pending', 0)",
                uuid4(),
                user_id,
            )


async def competitor_columns(db) -> set[str]:
    rows = await db.fetch(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'competitor'"
    )
    return {row[0] for row in rows}


async def constraints(db) -> set[str]:
    rows = await db.fetch(
        "SELECT conname FROM pg_constraint WHERE conrelid = 'competitor'::regclass"
    )
    return {row[0] for row in rows}


async def test_competitors_get_a_product_and_the_change_can_be_undone(database):  # noqa: F811
    url, connect = database
    alembic(url, "upgrade", BEFORE)
    db = await connect()
    await add_users(db, "Acme", competitors=2)
    await db.close()

    alembic(url, "upgrade", "head")

    db = await connect()
    products = await db.fetch("SELECT id, user_id, name FROM product")
    competitors = await db.fetch("SELECT user_id, product_id FROM competitor")
    [(product_id, product_user, product_name)] = [tuple(row) for row in products]
    assert product_name == "Acme"  # and the user with no competitors got none
    assert {(row["user_id"], row["product_id"]) for row in competitors} == {
        (product_user, product_id)
    }
    assert len(competitors) == 2
    assert "competitor_product_id_name_key" in await constraints(db)
    assert "competitor_user_id_name_key" not in await constraints(db)
    await db.close()

    alembic(url, "downgrade", BEFORE)

    db = await connect()
    assert "product_id" not in await competitor_columns(db)
    assert "competitor_user_id_name_key" in await constraints(db)
    assert await db.fetchval("SELECT count(*) FROM competitor") == 2
    await db.close()

    alembic(url, "upgrade", "head")

    db = await connect()
    assert "product_id" in await competitor_columns(db)
    assert await db.fetchval("SELECT count(*) FROM competitor") == 2
    await db.close()


async def test_a_user_with_no_company_gets_a_product_called_my_product(database):  # noqa: F811
    url, connect = database
    alembic(url, "upgrade", BEFORE)
    db = await connect()
    await add_users(db, None)
    await db.close()

    alembic(url, "upgrade", "head")

    db = await connect()
    assert await db.fetchval("SELECT name FROM product") == "My product"
    await db.close()
