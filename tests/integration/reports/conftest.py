"""`src` is imported inside fixtures: this file can load before the test settings."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel.ext.asyncio.session import AsyncSession


@pytest.fixture(autouse=True)
def registered_models() -> None:
    """Relationships need every model, which the app's database module imports."""
    import src.db.models  # noqa: F401


@pytest.fixture
async def other_user(db_session: AsyncSession):
    from src.auth.models import User

    user = User(first_name="Bola", last_name="Ade", email="bola@example.com")
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
def save_report(db_session: AsyncSession):
    """Saves a report, with its own competitor, `age` minutes in the past."""
    from src.competitors.models import Competitor
    from src.reports.enums import ReportStatus
    from src.reports.models import Report

    async def save(
        user, age: int = 0, content: str = "# Report", email_pending: bool = True
    ):
        competitor = Competitor(
            user_id=user.id,
            name=f"Rival {uuid.uuid4().hex[:8]}",
            main_url="https://rival.example",
        )
        db_session.add(competitor)
        await db_session.flush()
        report = Report(
            user_id=user.id,
            competitor_id=competitor.id,
            content=content,
            quality_score=4.5,
            sources_count=3,
            status=ReportStatus.completed,
            email_pending=email_pending,
            created_at=datetime.now(UTC) - timedelta(minutes=age),
        )
        db_session.add(report)
        await db_session.commit()
        return report

    return save


@pytest.fixture
def session_factory(db_connection):
    """Sessions inside the test's transaction. Use them one at a time."""

    def factory() -> AsyncSession:
        return AsyncSession(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return factory


class Outbox:
    """Stands in for the mail server: keeps what would have been sent."""

    def __init__(self) -> None:
        self.messages: list = []
        self.error: Exception | None = None
        self.delay = 0.0

    async def send(self, message) -> None:
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        self.messages.append(message)


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Outbox:
    from fastapi_mail import FastMail

    box = Outbox()

    async def send_message(_mailer, message, *args, **kwargs) -> None:
        await box.send(message)

    monkeypatch.setattr(FastMail, "send_message", send_message)
    return box
