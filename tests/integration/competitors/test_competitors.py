import asyncio
import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.competitors.dependencies import get_site_discovery
from src.competitors.models import Competitor
from src.competitors.repository import CompetitorRepository
from tests.integration.competitors.conftest import make_discovery
from tests.integration.competitors.test_discovery import sitemap_site
from tests.integration.products.conftest import ensure_product

URL = "/api/v1/competitors"


async def add(
    client: AsyncClient,
    name: str = "Grey",
    main_url: str = "grey.com",
    product_id: str | None = None,
):
    return await client.post(
        URL,
        json={
            "product_id": product_id or await ensure_product(client),
            "name": name,
            "main_url": main_url,
        },
    )


async def test_add_competitor_returns_before_discovery(auth_client: AsyncClient):
    response = await add(auth_client)

    assert response.status_code == 201
    body = response.json()["data"]
    assert body["main_url"] == "https://grey.com"
    assert body["discovery_status"] == "pending"
    assert body["sources"] == []


async def test_get_competitor_returns_sources(auth_client: AsyncClient, run_discovery):
    competitor_id = (await add(auth_client)).json()["data"]["id"]
    await run_discovery()

    response = await auth_client.get(f"{URL}/{competitor_id}")

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["discovery_status"] == "ready"
    assert "https://grey.com/pricing" in [s["url"] for s in body["sources"]]
    assert len(body["sources"]) == 5  # the home page and four common paths


async def test_update_competitor_returns_sources(
    auth_client: AsyncClient, run_discovery
):
    competitor_id = (await add(auth_client)).json()["data"]["id"]
    await run_discovery()

    response = await auth_client.patch(
        f"{URL}/{competitor_id}", json={"name": "Grey Inc"}
    )

    assert response.status_code == 200
    assert response.json()["data"]["name"] == "Grey Inc"
    assert len(response.json()["data"]["sources"]) == 5


async def test_delete_competitor_removes_it(auth_client: AsyncClient):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    assert (await auth_client.delete(f"{URL}/{competitor_id}")).status_code == 204
    assert (await auth_client.get(f"{URL}/{competitor_id}")).status_code == 404


async def test_get_competitor_unknown_id_returns_404(auth_client: AsyncClient):
    response = await auth_client.get(f"{URL}/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_add_competitor_duplicate_name_returns_409(auth_client: AsyncClient):
    await add(auth_client)

    response = await add(auth_client)

    assert response.status_code == 409
    assert response.json()["err_code"] == "competitor_already_exists"


async def test_add_competitor_lost_race_returns_409(auth_client: AsyncClient):
    """The read-then-write check can be passed by two requests; the database must refuse."""
    await add(auth_client)

    with patch.object(
        CompetitorRepository, "get_by_name_and_product", return_value=None
    ):
        response = await add(auth_client)

    assert response.status_code == 409


async def test_update_competitor_to_taken_name_returns_409(auth_client: AsyncClient):
    await add(auth_client)
    other_id = (await add(auth_client, "Raenest", "raenest.com")).json()["data"]["id"]

    response = await auth_client.patch(f"{URL}/{other_id}", json={"name": "Grey"})

    assert response.status_code == 409


async def test_add_competitor_concurrent_duplicates_create_one(
    committing_client: AsyncClient,
):
    product_id = await ensure_product(committing_client)

    responses = await asyncio.gather(
        *(add(committing_client, product_id=product_id) for _ in range(5))
    )

    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409, 409]
    assert (await committing_client.get(URL)).json()["meta"]["total"] == 1


@pytest.mark.parametrize(
    "main_url",
    [
        "http://169.254.169.254",
        "http://localhost",
        "http://127.0.0.1:8000",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://internal.test",
        "http://does-not-resolve.test",
    ],
)
async def test_add_competitor_unsafe_url_returns_422(
    auth_client: AsyncClient, main_url: str
):
    response = await add(auth_client, main_url=main_url)

    assert response.status_code == 422
    assert response.json()["err_code"] == "unsafe_url"
    assert (await auth_client.get(URL)).json()["data"] == []


async def test_update_competitor_unsafe_url_returns_422(auth_client: AsyncClient):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    response = await auth_client.patch(
        f"{URL}/{competitor_id}", json={"main_url": "http://169.254.169.254"}
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"name": None},
        {"main_url": None},
        {"name": "   "},
        {"name": "x" * 51},
        {"main_url": "javascript:alert(1)"},
    ],
)
async def test_update_competitor_invalid_value_returns_422(
    auth_client: AsyncClient, body: dict
):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    response = await auth_client.patch(f"{URL}/{competitor_id}", json=body)

    assert response.status_code == 422


async def test_list_competitors_paginates(auth_client: AsyncClient):
    await add(auth_client)
    await add(auth_client, "Raenest", "raenest.com")

    response = await auth_client.get(URL, params={"limit": 1, "offset": 1})

    body = response.json()
    assert body["status"] == "success"
    assert body["meta"] == {"total": 2, "limit": 1, "offset": 1}
    assert len(body["data"]) == 1


async def test_get_competitor_of_another_user_returns_404(
    auth_client: AsyncClient, db_session: AsyncSession
):
    other = User(first_name="Other", last_name="User", email="other@example.com")
    db_session.add(other)
    await db_session.flush()
    competitor = Competitor(
        user_id=other.id, name="Theirs", main_url="https://grey.com"
    )
    db_session.add(competitor)
    await db_session.commit()

    response = await auth_client.get(f"{URL}/{competitor.uuid}")

    assert response.status_code == 404
    assert response.json()["err_code"] == "not_found"


async def test_add_competitor_saves_its_most_useful_pages(
    app, auth_client, run_discovery
):
    filler = [f"/customers/story-{n}" for n in range(30)]
    site = sitemap_site(["/careers", *filler, "/features", "/pricing"])
    app.dependency_overrides[get_site_discovery] = lambda: make_discovery(site)

    response = await auth_client.post(
        URL,
        json={
            "product_id": await ensure_product(auth_client),
            "name": "Grey",
            "main_url": "https://grey.com",
        },
    )

    assert response.status_code == 201
    await run_discovery()
    saved = await auth_client.get(f"{URL}/{response.json()['data']['id']}")
    urls = [source["url"] for source in saved.json()["data"]["sources"]]
    assert len(urls) == 10
    assert "https://grey.com/pricing" in urls
    assert "https://grey.com/features" in urls
    assert "https://grey.com/careers" not in urls


async def test_add_competitor_removes_control_characters_from_the_name(
    auth_client: AsyncClient,
):
    response = await add(auth_client, name="Gr\x00e\x01y\x0b \ufffeCo")

    assert response.status_code == 201
    assert response.json()["data"]["name"] == "Grey Co"


async def test_add_competitor_name_of_only_control_characters_is_422(
    auth_client: AsyncClient,
):
    response = await add(auth_client, name="\x01\x02")

    assert response.status_code == 422
    assert "name" in response.json()["errors"]


async def test_update_competitor_removes_control_characters_from_the_name(
    auth_client: AsyncClient,
):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    response = await auth_client.patch(
        f"{URL}/{competitor_id}", json={"name": "New\x1b name"}
    )

    assert response.status_code == 200
    assert response.json()["data"]["name"] == "New name"
