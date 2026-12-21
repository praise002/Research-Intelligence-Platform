"""Spec 015.2: every competitor belongs to one product."""

import uuid

import pytest
from httpx import AsyncClient

from src.auth.enums import UserPlan
from src.auth.models import User
from src.competitors.models import Competitor
from src.products.models import Product
from tests.integration.products.conftest import ensure_product

URL = "/api/v1/competitors"
PRODUCTS = "/api/v1/products"


@pytest.fixture
async def paid(db_session, current_user: User) -> User:
    current_user.plan = UserPlan.paid
    db_session.add(current_user)
    await db_session.commit()
    return current_user


async def add(client: AsyncClient, product_id, name: str = "Grey"):
    body = {"name": name, "main_url": "grey.com"}
    if product_id is not None:
        body["product_id"] = product_id
    return await client.post(URL, json=body)


async def make_product(db_session, user, name: str) -> Product:
    product = Product(user_id=user.id, name=name)
    db_session.add(product)
    await db_session.commit()
    return product


async def test_add_competitor_attaches_it_to_the_product(auth_client: AsyncClient):
    """AC-PRD-7."""
    product_id = await ensure_product(auth_client)

    response = await add(auth_client, product_id)

    assert response.status_code == 201
    assert response.json()["data"]["product_id"] == product_id


async def test_competitor_lists_and_reads_show_their_product(auth_client: AsyncClient):
    product_id = await ensure_product(auth_client)
    competitor_id = (await add(auth_client, product_id)).json()["data"]["id"]

    listed = (await auth_client.get(URL)).json()["data"]
    read = (await auth_client.get(f"{URL}/{competitor_id}")).json()["data"]

    assert [item["product_id"] for item in listed] == [product_id]
    assert read["product_id"] == product_id


async def test_add_competitor_without_a_product_is_422(auth_client: AsyncClient):
    """AC-PRD-7."""
    response = await add(auth_client, None)

    assert response.status_code == 422
    assert (await auth_client.get(URL)).json()["meta"]["total"] == 0


async def test_add_competitor_to_another_users_product_is_404(
    auth_client: AsyncClient, db_session
):
    """AC-PRD-7: the same answer as for a product that does not exist."""
    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.flush()
    theirs = await make_product(db_session, other, "Theirs")

    response = await add(auth_client, str(theirs.uuid))
    unknown = await add(auth_client, str(uuid.uuid4()))

    assert response.status_code == 404
    assert unknown.status_code == 404
    assert response.json()["message"] == unknown.json()["message"]
    assert (await auth_client.get(URL)).json()["meta"]["total"] == 0


async def test_same_competitor_under_two_products_is_accepted(
    auth_client: AsyncClient, paid
):
    """AC-PRD-8."""
    first = await ensure_product(auth_client, "First")
    second = await ensure_product(auth_client, "Second")

    one = await add(auth_client, first)
    two = await add(auth_client, second)

    assert (one.status_code, two.status_code) == (201, 201)
    assert one.json()["data"]["id"] != two.json()["data"]["id"]
    assert one.json()["data"]["product_id"] != two.json()["data"]["product_id"]


async def test_same_competitor_twice_under_one_product_is_refused(
    auth_client: AsyncClient,
):
    """AC-PRD-8."""
    product_id = await ensure_product(auth_client)
    await add(auth_client, product_id)

    response = await add(auth_client, product_id)

    assert response.status_code == 409
    assert response.json()["err_code"] == "competitor_already_exists"


async def test_renaming_into_a_name_used_in_the_same_product_is_refused(
    auth_client: AsyncClient,
):
    product_id = await ensure_product(auth_client)
    await add(auth_client, product_id, "Grey")
    other = (await add(auth_client, product_id, "Pale")).json()["data"]["id"]

    response = await auth_client.patch(f"{URL}/{other}", json={"name": "Grey"})

    assert response.status_code == 409


async def test_product_with_competitors_cannot_be_deleted(auth_client: AsyncClient):
    """AC-PRD-9: nothing is deleted behind the user's back."""
    product_id = await ensure_product(auth_client)
    competitor_id = (await add(auth_client, product_id)).json()["data"]["id"]

    response = await auth_client.delete(f"{PRODUCTS}/{product_id}")

    assert response.status_code == 409
    assert response.json()["err_code"] == "product_has_competitors"
    assert (await auth_client.get(f"{PRODUCTS}/{product_id}")).status_code == 200
    assert (await auth_client.get(f"{URL}/{competitor_id}")).status_code == 200


async def test_product_can_be_deleted_once_its_competitors_are_gone(
    auth_client: AsyncClient,
):
    """AC-PRD-9."""
    product_id = await ensure_product(auth_client)
    competitor_id = (await add(auth_client, product_id)).json()["data"]["id"]
    await auth_client.delete(f"{URL}/{competitor_id}")

    response = await auth_client.delete(f"{PRODUCTS}/{product_id}")

    assert response.status_code == 204


async def test_competitor_limit_counts_every_product_together(
    auth_client: AsyncClient, db_session, paid, monkeypatch
):
    """AC-PRD-10."""
    monkeypatch.setattr("src.config.settings.PAID_COMPETITORS", 3)
    first = await make_product(db_session, paid, "First")
    second = await make_product(db_session, paid, "Second")
    for product, name in ((first, "A"), (first, "B"), (second, "C")):
        db_session.add(
            Competitor(
                user_id=paid.id,
                product_id=product.id,
                name=name,
                main_url="https://x.example",
            )
        )
    await db_session.commit()

    response = await add(auth_client, str(second.uuid), "D")

    assert response.status_code == 409
    assert response.json()["err_code"] == "competitor_limit_reached"


async def test_database_refuses_a_competitor_with_no_product(db_session, current_user):
    """R-PRD-4 holds in the table too, not only in the route."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError, match="product_id"):
        await db_session.execute(
            text(
                "INSERT INTO competitor (uuid, user_id, name, main_url, "
                "discovery_status, discovery_attempts) VALUES "
                "(gen_random_uuid(), :user_id, 'Grey', 'https://grey.com', "
                "'pending', 0)"
            ),
            {"user_id": current_user.id},
        )
