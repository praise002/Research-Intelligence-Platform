from fastapi import FastAPI, status

from src.errors import register_handlers
from src.products.exceptions import (
    ProductAlreadyExists,
    ProductHasCompetitors,
    ProductLimitReached,
    UnsafeProductWebsite,
)


def register_product_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            ProductAlreadyExists: status.HTTP_409_CONFLICT,
            ProductHasCompetitors: status.HTTP_409_CONFLICT,
            ProductLimitReached: status.HTTP_409_CONFLICT,
            UnsafeProductWebsite: status.HTTP_422_UNPROCESSABLE_CONTENT,
        },
    )
