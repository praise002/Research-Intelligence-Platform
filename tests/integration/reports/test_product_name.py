"""Spec 015.4 (R-PRD-20): a report says which product it was written for."""

from httpx import AsyncClient

from src.competitors.models import Competitor
from src.products.models import Product
from src.reports.enums import ReportStatus
from src.reports.models import Report


async def test_the_same_competitor_under_two_products_gives_reports_that_name_each(
    auth_client: AsyncClient, current_user, db_session
):
    """AC-PRD-21."""
    for name in ("First product", "Second product"):
        product = Product(user_id=current_user.id, name=name)
        db_session.add(product)
        await db_session.flush()
        competitor = Competitor(
            user_id=current_user.id,
            product_id=product.id,
            name="Grey",
            main_url="https://grey.com",
        )
        db_session.add(competitor)
        await db_session.flush()
        db_session.add(
            Report(
                user_id=current_user.id,
                competitor_id=competitor.id,
                content=f"# For {name}",
                quality_score=4.5,
                sources_count=3,
                status=ReportStatus.completed,
            )
        )
    await db_session.commit()

    listed = (await auth_client.get("/api/v1/reports")).json()["data"]
    [first] = [r for r in listed if r["competitor"]["product_name"] == "First product"]
    [second] = [
        r for r in listed if r["competitor"]["product_name"] == "Second product"
    ]
    read = (await auth_client.get(f"/api/v1/reports/{first['id']}")).json()["data"]

    assert first["competitor"]["name"] == second["competitor"]["name"] == "Grey"
    assert first["id"] != second["id"]
    assert first["competitor"]["product_id"] != second["competitor"]["product_id"]
    assert read["competitor"]["product_name"] == "First product"
