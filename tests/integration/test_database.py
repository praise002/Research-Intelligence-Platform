from datetime import datetime, timezone

from src.competitors.models import Competitor, CompetitorSource, SourceType


async def test_scrape_time_keeps_its_time_zone(db_session, current_user):
    """R-20: a time-zone-aware value could not be saved to a naive column."""
    competitor = Competitor(
        user_id=current_user.id, name="Grey", main_url="https://grey.com"
    )
    db_session.add(competitor)
    await db_session.flush()
    scraped = datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc)
    source = CompetitorSource(
        competitor_id=competitor.id,
        url="https://grey.com/pricing",
        source_type=SourceType.website,
        last_scraped_at=scraped,
    )
    db_session.add(source)
    await db_session.commit()
    await db_session.refresh(source)

    assert source.last_scraped_at == scraped


async def test_models_match_migrations():
    """AC-CNV-5: a model change without a migration fails here."""
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "check"], capture_output=True, text=True
    )

    assert result.returncode == 0, result.stdout + result.stderr
