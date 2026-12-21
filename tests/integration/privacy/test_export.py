"""AC-OPS-6 (R-OPS-7): an export holds all of a user's data."""

from httpx import AsyncClient

URL = "/api/v1/profile/export"

# Every table is either in the export or left out for a stated reason, and every
# one is emptied of an erased user's rows (test_deletion.py). A new table fails
# this test until it is placed.
EXPORTED = {
    "user",
    "product",
    "competitor",
    "competitorsource",
    "schedule",
    "job",
    "report",
    "feedback",
    "alert",
}
NOT_EXPORTED = {
    "jobcheckpoint": "working state of an unfinished run",
    "scansource": "hashes of pages already judged",
    "querycacheentry": "cached search results, kept for a day",
    "sourceembedding": "vectors for spotting repeats within a run",
    "admin_user": "staff accounts, not users' data",
    "monthlyusage": "totals that name no user",
    "audit_log": "security record, read by superusers only",
    "admin_audit_log": "what staff did",
}


def test_every_table_is_placed():
    from src.db.base import SQLModel

    assert set(SQLModel.metadata.tables) == EXPORTED | set(NOT_EXPORTED)


async def test_export_holds_everything_of_the_user_and_nothing_else(
    auth_client: AsyncClient, current_user, other_user, seed
):
    mine = await seed(current_user)
    theirs = await seed(other_user)
    user_id = str(current_user.uuid)

    response = await auth_client.get(URL)

    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="arcip-export.json"'
    )
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["status"] == "success"
    data = body["data"]
    assert data["profile"]["id"] == user_id
    assert data["profile"]["email"] == "ada@example.com"
    assert data["schedule"]["status"] == "active"
    [product] = data["products"]
    assert product["id"] == str(mine["product"].uuid)
    assert product["name"] == mine["product"].name
    assert product["description"] == mine["product"].description
    [competitor] = data["competitors"]
    assert competitor["id"] == str(mine["competitor"].uuid)
    assert [page["url"] for page in competitor["sources"]] == [mine["page"].url]
    assert {job["id"] for job in data["jobs"]} == {
        str(mine["done"].uuid),
        str(mine["waiting"].uuid),
    }
    [report] = data["reports"]
    assert report["content"] == mine["report"].content
    assert report["feedback"]["comment"] == mine["feedback"].comment
    [alert] = data["alerts"]
    assert alert["content"] == mine["alert"].content
    assert theirs["tag"] not in response.text
    assert str(other_user.uuid) not in response.text
    assert "quality_score" not in response.text
    assert "cost_usd" not in response.text


async def test_export_of_a_new_account_is_empty(auth_client: AsyncClient):
    data = (await auth_client.get(URL)).json()["data"]

    assert data["schedule"] is None
    assert [
        data[key] for key in ("products", "competitors", "jobs", "reports", "alerts")
    ] == [
        [],
        [],
        [],
        [],
        [],
    ]


async def test_export_without_token_is_401(client: AsyncClient):
    assert (await client.get(URL)).status_code == 401
