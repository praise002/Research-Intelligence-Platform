"""AC-SCH-6 (R-SCH-6): users list and read their own alerts."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.db.models import Alert, Competitor

URL = "/api/v1/alerts"
SOURCE = "https://acme.example/pricing"


@pytest.fixture
async def other_user(db_session: AsyncSession) -> User:
    user = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
def save_alert(db_session: AsyncSession):
    """Saves an alert, with its own competitor, `age` minutes in the past."""

    async def save(user: User, age: int = 0, content: str = "Price changed."):
        competitor = Competitor(
            user_id=user.id,
            name=f"Rival {uuid.uuid4().hex[:8]}",
            main_url="https://rival.example",
        )
        db_session.add(competitor)
        await db_session.flush()
        alert = Alert(
            user_id=user.id,
            competitor_id=competitor.id,
            signal_type="pricing",
            content=content,
            source_url=SOURCE,
            email_pending=True,
            created_at=datetime.now(UTC) - timedelta(minutes=age),
        )
        db_session.add(alert)
        await db_session.commit()
        return alert

    return save


async def test_list_alerts_returns_own_newest_first(
    db_session, auth_client: AsyncClient, current_user, other_user, save_alert
):
    old = await save_alert(current_user, age=60)
    new = await save_alert(current_user)
    await save_alert(other_user)

    response = await auth_client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert [item["id"] for item in body["data"]] == [str(new.uuid), str(old.uuid)]
    assert body["meta"] == {"total": 2, "limit": 20, "offset": 0}
    first = body["data"][0]
    assert set(first) == {
        "id",
        "signal_type",
        "content",
        "source_url",
        "created_at",
        "delivered_at",
        "competitor",
    }
    assert first["signal_type"] == "pricing"
    assert first["competitor"]["id"] == str(
        (await db_session.get(Competitor, new.competitor_id)).uuid
    )


async def test_list_alerts_pages_through_every_alert_once(
    auth_client: AsyncClient, current_user, save_alert
):
    saved = [await save_alert(current_user, age=age) for age in range(5)]
    seen = []

    for offset in (0, 2, 4):
        body = (
            await auth_client.get(URL, params={"limit": 2, "offset": offset})
        ).json()
        assert body["meta"] == {"total": 5, "limit": 2, "offset": offset}
        seen += [item["id"] for item in body["data"]]

    assert seen == [str(alert.uuid) for alert in saved]


async def test_list_alerts_without_alerts_is_empty(auth_client: AsyncClient):
    response = await auth_client.get(URL)

    assert response.json()["data"] == []
    assert response.json()["meta"]["total"] == 0


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"limit": "many"}]
)
async def test_list_alerts_invalid_page_returns_422(
    auth_client: AsyncClient, params: dict
):
    response = await auth_client.get(URL, params=params)

    assert response.status_code == 422
    assert response.json()["err_code"] == "validation_error"


async def test_list_alerts_shortens_long_content(
    auth_client: AsyncClient, current_user, save_alert
):
    await save_alert(current_user, content="x" * 120)
    await save_alert(current_user, age=1, content="y" * 300)

    short, long = (await auth_client.get(URL)).json()["data"]

    assert short["content"] == "x" * 120
    assert long["content"] == "y" * 119 + "…"


async def test_get_alert_own_returns_it_in_full(
    db_session, auth_client: AsyncClient, current_user, save_alert
):
    alert = await save_alert(current_user, content="y" * 300)

    response = await auth_client.get(f"{URL}/{alert.uuid}")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["content"] == "y" * 300
    assert data["source_url"] == SOURCE
    assert data["delivered_at"] is None
    assert data["competitor"]["id"] == str(
        (await db_session.get(Competitor, alert.competitor_id)).uuid
    )
    # How delivery is going is internal.
    assert "email_pending" not in data and "delivery_attempts" not in data


@pytest.mark.parametrize("owned_by_another", [True, False])
async def test_get_alert_not_own_returns_404(
    auth_client: AsyncClient, other_user, save_alert, owned_by_another: bool
):
    alert_id = uuid.uuid4()
    if owned_by_another:
        alert_id = (await save_alert(other_user)).uuid

    response = await auth_client.get(f"{URL}/{alert_id}")

    assert response.status_code == 404
    assert response.json() == {
        "status": "failure",
        "message": "Alert not found",
        "err_code": "not_found",
    }


async def test_get_alert_bad_id_returns_422(auth_client: AsyncClient):
    assert (await auth_client.get(f"{URL}/nope")).status_code == 422


@pytest.mark.parametrize("path", ["", f"/{uuid.UUID(int=1)}"])
async def test_alerts_without_token_returns_401(client: AsyncClient, path: str):
    assert (await client.get(f"{URL}{path}")).status_code == 401
