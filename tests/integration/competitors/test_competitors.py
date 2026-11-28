import asyncio
import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.competitors.dependencies import get_site_discovery
from src.competitors.models import Competitor
from src.competitors.repository import (
    CompetitorRepository,
    CompetitorSourceRepository,
)
from src.config import settings
from src.db.database import get_session
from tests.integration.competitors.conftest import make_discovery
from tests.integration.competitors.test_discovery import sitemap_site

URL = "/api/v1/competitors"


async def add(client: AsyncClient, name: str = "Grey", main_url: str = "grey.com"):
    return await client.post(URL, json={"name": name, "main_url": main_url})


async def test_add_competitor_returns_sources(auth_client: AsyncClient):
    response = await add(auth_client)

    assert response.status_code == 201
    body = response.json()["data"]
    assert body["main_url"] == "https://grey.com"
    assert "https://grey.com/pricing" in [s["url"] for s in body["sources"]]


async def test_get_competitor_returns_sources(auth_client: AsyncClient):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    response = await auth_client.get(f"{URL}/{competitor_id}")

    assert response.status_code == 200
    assert len(response.json()["data"]["sources"]) == 4


async def test_update_competitor_returns_sources(auth_client: AsyncClient):
    competitor_id = (await add(auth_client)).json()["data"]["id"]

    response = await auth_client.patch(
        f"{URL}/{competitor_id}", json={"name": "Grey Inc"}
    )

    assert response.status_code == 200
    assert response.json()["data"]["name"] == "Grey Inc"
    assert len(response.json()["data"]["sources"]) == 4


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

    with patch.object(CompetitorRepository, "get_by_name_and_user", return_value=None):
        response = await add(auth_client)

    assert response.status_code == 409


async def test_update_competitor_to_taken_name_returns_409(auth_client: AsyncClient):
    await add(auth_client)
    other_id = (await add(auth_client, "Raenest", "raenest.com")).json()["data"]["id"]

    response = await auth_client.patch(f"{URL}/{other_id}", json={"name": "Grey"})

    assert response.status_code == 409


@pytest.fixture
async def committing_client(app, client: AsyncClient):
    """Real, separate database sessions so two requests can truly overlap."""
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)

    async def real_session():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    user = User(
        first_name="Race", last_name="User", email=f"{uuid.uuid4()}@example.com"
    )
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add(user)
        await session.commit()

    app.dependency_overrides[get_session] = real_session
    app.dependency_overrides[get_current_user] = lambda: user
    yield client

    async with AsyncSession(engine) as session:
        await session.delete(await session.get(User, user.id))
        await session.commit()
    await engine.dispose()


async def test_add_competitor_concurrent_duplicates_create_one(
    committing_client: AsyncClient,
):
    responses = await asyncio.gather(*(add(committing_client) for _ in range(5)))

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


async def test_add_competitor_failing_midway_leaves_no_rows(auth_client: AsyncClient):
    """AC-CNV-1: the competitor and its pages are saved together or not at all."""
    with (
        patch.object(
            CompetitorSourceRepository, "bulk_create", side_effect=RuntimeError("boom")
        ),
        pytest.raises(RuntimeError),
    ):
        await add(auth_client)

    assert (await auth_client.get(URL)).json()["meta"]["total"] == 0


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

    response = await auth_client.get(f"{URL}/{competitor.id}")

    assert response.status_code == 404
    assert response.json()["err_code"] == "not_found"


async def test_add_competitor_saves_its_most_useful_pages(app, auth_client):
    filler = [f"/customers/story-{n}" for n in range(30)]
    site = sitemap_site(["/careers", *filler, "/features", "/pricing"])
    app.dependency_overrides[get_site_discovery] = lambda: make_discovery(site)

    response = await auth_client.post(
        URL, json={"name": "Grey", "main_url": "https://grey.com"}
    )

    assert response.status_code == 201
    urls = [source["url"] for source in response.json()["data"]["sources"]]
    assert len(urls) == 10
    assert "https://grey.com/pricing" in urls
    assert "https://grey.com/features" in urls
    assert "https://grey.com/careers" not in urls
