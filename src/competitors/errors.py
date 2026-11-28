from fastapi import FastAPI, status

from src.competitors.exceptions import (
    CompetitorAlreadyExists,
    SourceDiscoveryFailed,
    UnsafeCompetitorUrl,
)
from src.errors import register_handlers


def register_competitor_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            CompetitorAlreadyExists: status.HTTP_409_CONFLICT,
            SourceDiscoveryFailed: status.HTTP_500_INTERNAL_SERVER_ERROR,
            UnsafeCompetitorUrl: status.HTTP_422_UNPROCESSABLE_CONTENT,
        },
    )
