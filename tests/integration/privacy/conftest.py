"""`src` is imported inside functions: this file can load before the test settings."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture(autouse=True)
def registered_models() -> None:
    import src.db.models  # noqa: F401


@pytest.fixture
def session_factory(db_connection):
    """Sessions inside the test's transaction. Use them one at a time."""
    from sqlmodel.ext.asyncio.session import AsyncSession

    def factory() -> AsyncSession:
        return AsyncSession(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return factory


@pytest.fixture
async def other_user(db_session):
    from src.auth.models import User

    user = User(first_name="Bo", last_name="Eze", email="bo@example.com")
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
def seed(db_session):
    """Gives a user one row in every table that can hold their data."""

    async def save(user) -> dict:
        from src.db import models as m
        from src.research.enums import JobStatus
        from src.research.models import EMBEDDING_DIMENSIONS
        from src.schedule.enums import ScheduleStatus

        tag = uuid.uuid4().hex[:8]
        vector = [1.0, *([0.0] * (EMBEDDING_DIMENSIONS - 1))]

        async def add(row):
            db_session.add(row)
            await db_session.flush()
            return row

        product = await add(
            m.Product(
                user_id=user.id,
                name=f"Mine {tag}",
                website=f"https://{tag}.mine.example",
                description=f"What we sell {tag}",
            )
        )
        competitor = await add(
            m.Competitor(
                user_id=user.id,
                name=f"Rival {tag}",
                main_url=f"https://{tag}.example",
            )
        )
        owned = {"user_id": user.id, "competitor_id": competitor.id}
        page = await add(
            m.CompetitorSource(
                competitor_id=competitor.id,
                url=f"https://{tag}.example/pricing",
                source_type="website",
            )
        )
        done = await add(m.Job(**owned, status=JobStatus.completed))
        waiting = await add(m.Job(**owned, status=JobStatus.running))
        await add(m.JobCheckpoint(job_id=waiting.id, step="gather", state={}))
        report = await add(
            m.Report(
                **owned,
                job_id=done.id,
                content=f"Report text {tag}",
                quality_score=3.0,
                email_pending=True,
            )
        )
        feedback = await add(
            m.Feedback(
                report_id=report.id, user_id=user.id, rating=2, comment=f"Weak {tag}"
            )
        )
        alert = await add(
            m.Alert(
                **owned,
                signal_type="pricing",
                content=f"Price change {tag}",
                email_pending=True,
            )
        )
        await add(
            m.ScanSource(competitor_id=competitor.id, url_hash=tag, content_hash=tag)
        )
        schedule = await add(
            m.Schedule(
                user_id=user.id,
                status=ScheduleStatus.active,
                next_run_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
        await add(
            m.QueryCacheEntry(
                scope=str(competitor.uuid),
                params="p",
                query=f"query {tag}",
                embedding=vector,
                results=[],
            )
        )
        await add(
            m.SourceEmbedding(
                run_id=done.uuid, url=f"https://{tag}.example", embedding=vector
            )
        )
        await db_session.commit()
        return {
            "tag": tag,
            "product": product,
            "competitor": competitor,
            "page": page,
            "done": done,
            "waiting": waiting,
            "report": report,
            "feedback": feedback,
            "alert": alert,
            "schedule": schedule,
        }

    return save


@pytest.fixture
def count(session_factory):
    """How many rows a table holds."""

    async def rows(table: str) -> int:
        from sqlalchemy import func, select

        from src.db.base import SQLModel

        async with session_factory() as session:
            statement = select(func.count()).select_from(
                SQLModel.metadata.tables[table]
            )
            return (await session.exec(statement)).scalar_one()

    return rows
