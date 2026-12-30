from fastapi import FastAPI, status

from src.competitors.exceptions import (
    CompetitorAlreadyExists,
    CompetitorLimitReached,
    CompetitorNotReady,
    DiscoveryInProgress,
    UnsafeCompetitorUrl,
)
from src.errors import register_handlers


def register_competitor_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            CompetitorAlreadyExists: status.HTTP_409_CONFLICT,
            CompetitorLimitReached: status.HTTP_409_CONFLICT,
            CompetitorNotReady: status.HTTP_409_CONFLICT,
            DiscoveryInProgress: status.HTTP_409_CONFLICT,
            UnsafeCompetitorUrl: status.HTTP_422_UNPROCESSABLE_CONTENT,
        },
    )
