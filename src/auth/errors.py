from fastapi import FastAPI, status

from src.auth.exceptions import (
    AccessTokenRequired,
    GoogleAuthenticationFailed,
    InvalidLoginCode,
    InvalidToken,
    NotAuthenticated,
    RefreshTokenRequired,
    UserNotActive,
)
from src.errors import register_handlers


def register_auth_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            NotAuthenticated: status.HTTP_401_UNAUTHORIZED,
            InvalidToken: status.HTTP_401_UNAUTHORIZED,
            AccessTokenRequired: status.HTTP_401_UNAUTHORIZED,
            RefreshTokenRequired: status.HTTP_401_UNAUTHORIZED,
            GoogleAuthenticationFailed: status.HTTP_401_UNAUTHORIZED,
            InvalidLoginCode: status.HTTP_401_UNAUTHORIZED,
            UserNotActive: status.HTTP_403_FORBIDDEN,
        },
    )
