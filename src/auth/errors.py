from fastapi import FastAPI, status

from src.auth.exceptions import (
    AccessTokenRequired,
    AccountNotVerified,
    CurrentPasswordIncorrect,
    GoogleAuthenticationFailed,
    InvalidCode,
    InvalidCredentials,
    InvalidLoginCode,
    InvalidToken,
    NotAuthenticated,
    RefreshTokenRequired,
    UserAlreadyExists,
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
            InvalidCredentials: status.HTTP_401_UNAUTHORIZED,
            AccountNotVerified: status.HTTP_403_FORBIDDEN,
            UserAlreadyExists: status.HTTP_409_CONFLICT,
            InvalidCode: status.HTTP_400_BAD_REQUEST,
            CurrentPasswordIncorrect: status.HTTP_422_UNPROCESSABLE_CONTENT,
        },
    )
