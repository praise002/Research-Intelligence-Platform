"""Dependencies for research routes."""

from fastapi import Request

from src.providers.redis_client import RedisClient
from src.research.service import ResearchService


def get_research_service() -> ResearchService:
    return ResearchService()


def get_redis_cache(request: Request) -> RedisClient:
    return RedisClient(request.app.state.redis_client)
