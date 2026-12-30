"""Spec 015.1: a user's products."""

import uuid

import pytest
from httpx import AsyncClient

from src.auth.enums import UserPlan
from src.auth.models import User

URL = "/api/v1/products"
USAGE = "/api/v1/profile/usage"


async def add(client: AsyncClient, name: str = "SupportIQ", **fields):
    return await client.post(URL, json={"name": name, **fields})


@pytest.fixture
async def paid(db_session, current_user: User) -> User:
    current_user.plan = UserPlan.paid
    db_session.add(current_user)
    await db_session.commit()
    return current_user


@pytest.fixture
async def other_users_product(db_session) -> uuid.UUID:
    from src.products.models import Product

    other = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(other)
    await db_session.flush()
    product = Product(user_id=other.id, name="Theirs")
    db_session.add(product)
    await db_session.commit()
    return product.uuid


async def test_add_product_saves_and_returns_it(auth_client: AsyncClient):
    """AC-PRD-1."""
    response = await add(
        auth_client,
        website="usesupportiq.com",
        description="  Answers support tickets.  ",
    )

    assert response.status_code == 201
    body = response.json()["data"]
    assert uuid.UUID(body["id"])
    assert (body["name"], body["website"], body["description"]) == (
        "SupportIQ",
        "https://usesupportiq.com",
        "Answers support tickets.",
    )
    assert "user_id" not in body


async def test_add_product_with_only_a_name_is_accepted(auth_client: AsyncClient):
    response = await add(auth_client)

    assert response.status_code == 201
    body = response.json()["data"]
    assert (body["website"], body["description"]) == (None, None)


@pytest.mark.parametrize(
    "website", ["http://localhost", "internal.test", "10.0.0.5", "not a url"]
)
async def test_add_product_with_a_website_that_is_not_public_is_refused(
    auth_client: AsyncClient, website: str
):
    """AC-PRD-2: nothing is saved."""
    response = await add(auth_client, website=website)

    assert response.status_code == 422
    assert (await auth_client.get(URL)).json()["meta"]["total"] == 0


@pytest.mark.parametrize(
    "fields",
    [
        {"name": "x" * 51},
        {"name": "   "},
        {"description": "   "},
        {"description": "x" * 1001},
    ],
)
async def test_add_product_with_a_bad_name_or_description_is_refused(
    auth_client: AsyncClient, fields: dict
):
    """AC-PRD-2."""
    body = {"name": "SupportIQ", **fields}

    response = await auth_client.post(URL, json=body)

    assert response.status_code == 422


async def test_add_product_with_a_name_in_use_is_refused(
    auth_client: AsyncClient, paid
):
    """AC-PRD-3."""
    await add(auth_client)

    response = await add(auth_client)

    assert response.status_code == 409
    assert response.json()["err_code"] == "product_already_exists"


async def test_list_shows_only_my_products(
    auth_client: AsyncClient, paid, other_users_product
):
    """AC-PRD-4."""
    await add(auth_client, "First")
    await add(auth_client, "Second")

    response = await auth_client.get(URL, params={"limit": 1})

    body = response.json()
    assert [item["name"] for item in body["data"]] == ["First"]
    assert body["meta"] == {"total": 2, "limit": 1, "offset": 0}
    assert str(other_users_product) not in response.text


async def test_list_pages_with_an_offset(auth_client: AsyncClient, paid):
    """AC-PRD-4: the second page holds the product after the first."""
    for name in ("First", "Second", "Third"):
        await add(auth_client, name)

    response = await auth_client.get(URL, params={"limit": 1, "offset": 1})

    body = response.json()
    assert [item["name"] for item in body["data"]] == ["Second"]
    assert body["meta"] == {"total": 3, "limit": 1, "offset": 1}


async def test_get_another_users_product_is_404(
    auth_client: AsyncClient, other_users_product
):
    """AC-PRD-4."""
    url = f"{URL}/{other_users_product}"

    assert (await auth_client.get(url)).status_code == 404
    assert (await auth_client.patch(url, json={"name": "Mine"})).status_code == 404
    assert (await auth_client.delete(url)).status_code == 404
    assert (await auth_client.get(f"{URL}/{uuid.uuid4()}")).status_code == 404


async def test_update_changes_only_the_fields_sent(auth_client: AsyncClient):
    """AC-PRD-5."""
    product_id = (
        await add(auth_client, website="usesupportiq.com", description="Tickets.")
    ).json()["data"]["id"]

    response = await auth_client.patch(
        f"{URL}/{product_id}", json={"description": "Answers tickets."}
    )

    body = response.json()["data"]
    assert (body["name"], body["website"], body["description"]) == (
        "SupportIQ",
        "https://usesupportiq.com",
        "Answers tickets.",
    )


async def test_update_with_null_clears_a_field(auth_client: AsyncClient):
    """AC-PRD-5."""
    product_id = (
        await add(auth_client, website="usesupportiq.com", description="Tickets.")
    ).json()["data"]["id"]

    response = await auth_client.patch(
        f"{URL}/{product_id}", json={"website": None, "description": None}
    )

    body = response.json()["data"]
    assert (body["website"], body["description"]) == (None, None)


async def test_update_cannot_clear_the_name(auth_client: AsyncClient):
    product_id = (await add(auth_client)).json()["data"]["id"]

    response = await auth_client.patch(f"{URL}/{product_id}", json={"name": None})

    assert response.status_code == 422


async def test_update_to_a_website_that_is_not_public_changes_nothing(
    auth_client: AsyncClient,
):
    """AC-PRD-2."""
    product_id = (await add(auth_client, website="usesupportiq.com")).json()["data"][
        "id"
    ]

    response = await auth_client.patch(
        f"{URL}/{product_id}", json={"website": "http://localhost"}
    )

    assert response.status_code == 422
    after = (await auth_client.get(f"{URL}/{product_id}")).json()["data"]
    assert after["website"] == "https://usesupportiq.com"


async def test_update_to_a_name_in_use_is_refused(auth_client: AsyncClient, paid):
    """AC-PRD-3."""
    await add(auth_client, "First")
    second = (await add(auth_client, "Second")).json()["data"]["id"]

    response = await auth_client.patch(f"{URL}/{second}", json={"name": "First"})

    assert response.status_code == 409
    assert response.json()["err_code"] == "product_already_exists"


async def test_delete_removes_the_product(auth_client: AsyncClient):
    product_id = (await add(auth_client)).json()["data"]["id"]

    assert (await auth_client.delete(f"{URL}/{product_id}")).status_code == 204
    assert (await auth_client.get(f"{URL}/{product_id}")).status_code == 404


async def test_free_plan_allows_one_product(auth_client: AsyncClient):
    """AC-PRD-6."""
    assert (await add(auth_client, "First")).status_code == 201

    response = await add(auth_client, "Second")

    assert response.status_code == 409
    assert response.json()["err_code"] == "product_limit_reached"


async def test_paid_plan_allows_five_products(auth_client: AsyncClient, paid):
    """AC-PRD-6."""
    for number in range(5):
        assert (await add(auth_client, f"P{number}")).status_code == 201

    response = await add(auth_client, "P5")

    assert response.status_code == 409
    assert response.json()["err_code"] == "product_limit_reached"


async def test_deleting_a_product_makes_room_for_another(auth_client: AsyncClient):
    first = (await add(auth_client, "First")).json()["data"]["id"]
    await auth_client.delete(f"{URL}/{first}")

    assert (await add(auth_client, "Second")).status_code == 201


async def test_usage_shows_products_used_and_allowed(auth_client: AsyncClient):
    """AC-PRD-6."""
    await add(auth_client)

    data = (await auth_client.get(USAGE)).json()["data"]

    assert (data["products_used"], data["products_allowed"]) == (1, 1)


async def test_product_changes_are_recorded_by_field_name(
    auth_client: AsyncClient, current_user, entries
):
    """AC-PRD-12; a change that changes nothing leaves no row."""
    product_id = (await add(auth_client, website="usesupportiq.com")).json()["data"][
        "id"
    ]
    url = f"{URL}/{product_id}"

    await auth_client.patch(url, json={"description": "Tickets."})
    await auth_client.patch(url, json={"description": "Tickets."})
    await auth_client.delete(url)

    rows = [row for row in await entries() if row.actor_id == current_user.uuid]
    assert [
        (row.action, row.target_type, str(row.target_id), row.changed_fields)
        for row in rows
    ] == [
        ("product.created", "product", product_id, []),
        ("product.updated", "product", product_id, ["description"]),
        ("product.deleted", "product", product_id, []),
    ]
    assert "Tickets." not in str([row.changed_fields for row in rows])


@pytest.mark.parametrize("method", ["get", "post"])
async def test_products_without_a_token_is_401(client: AsyncClient, method: str):
    response = await getattr(client, method)(URL)

    assert response.status_code == 401
