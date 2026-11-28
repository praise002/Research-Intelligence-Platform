"""Research for a saved competitor. Jobs and saved reports come with 004 and 005."""

import uuid
from dataclasses import dataclass

from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.clients import ResearchClients
from src.agent.graph import run_research
from src.agent.state import ResearchState, new_state
from src.competitors.pipes import rank_pages
from src.competitors.repository import CompetitorRepository
from src.config import settings
from src.exceptions import NotFound
from src.providers.usage import Usage, measure_usage
from src.research.enums import TriggerSource


@dataclass(frozen=True)
class ResearchRun:
    state: ResearchState
    usage: Usage


class ResearchService:
    def __init__(self, competitor_repo: CompetitorRepository | None = None) -> None:
        self.competitor_repo = competitor_repo or CompetitorRepository()

    async def research(
        self,
        competitor_id: uuid.UUID,
        clients: ResearchClients,
        session: AsyncSession,
    ) -> ResearchRun:
        """One full run, with the tokens and cost of its model calls."""
        competitor = await self.competitor_repo.get_by_id(competitor_id, session)
        if not competitor:
            raise NotFound("Competitor not found")
        state = new_state(
            competitor_id=competitor.id,
            competitor_name=competitor.name,
            competitor_url=competitor.main_url,
            user_id=competitor.user_id,
            job_id=uuid.uuid4(),
            trigger_source=TriggerSource.api,
            saved_pages=rank_pages(
                (source.url for source in competitor.competitor_sources),
                competitor.main_url,
                settings.SAVED_PAGE_LIMIT,
            ),
        )
        # A run takes minutes: no transaction stays open while it does.
        await session.commit()
        with measure_usage() as usage:
            result = await run_research(state, clients)
        return ResearchRun(state=result, usage=usage)
