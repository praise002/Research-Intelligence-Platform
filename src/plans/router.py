"""The signed-in user's plan and what is left of it."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.plans.dependencies import get_plan_service
from src.plans.schemas import UsageRead
from src.plans.service import PlanService
from src.providers.redis_client import RedisClient
from src.research.dependencies import get_redis_cache
from src.schemas import ApiResponse, ErrorResponse

router = APIRouter()


@router.get(
    "/usage",
    response_model=ApiResponse[UsageRead],
    summary="Read my plan usage",
    description=(
        "Your plan, the products and competitors you have and may have, and today's research "
        "runs. A day is 24 hours from the first run; `resets_at` is when it ends."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        403: {"model": ErrorResponse, "description": "Account disabled"},
        500: {"model": ErrorResponse, "description": "Usage cannot be read"},
    },
)
async def read_usage(
    current_user: Annotated[User, Depends(get_current_user)],
    redis: Annotated[RedisClient, Depends(get_redis_cache)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[PlanService, Depends(get_plan_service)],
) -> ApiResponse[UsageRead]:
    return ApiResponse(
        message="Usage retrieved",
        data=await service.usage(current_user, redis, session),
    )
