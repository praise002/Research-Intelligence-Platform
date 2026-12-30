"""
Dependencies for competitor routes.

`valid_competitor_id` is the guard for every route on one competitor. It
returns 404 both for a missing competitor and for another user's, so that IDs
cannot be enumerated.
"""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.competitors.discovery import SiteDiscovery
from src.competitors.models import Competitor
from src.competitors.service import CompetitorService
from src.db.database import get_session


def get_site_discovery() -> SiteDiscovery:
    return SiteDiscovery()


def get_competitor_service(
    discovery: Annotated[SiteDiscovery, Depends(get_site_discovery)],
) -> CompetitorService:
    return CompetitorService(discovery=discovery)


async def valid_competitor_id(
    competitor_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[CompetitorService, Depends(get_competitor_service)],
) -> Competitor:
    return await service.get_owned(competitor_id, current_user.id, session)
