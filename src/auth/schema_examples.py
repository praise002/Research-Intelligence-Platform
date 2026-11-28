"""OpenAPI `responses=` examples for the auth routes."""

from src.schemas import ErrorResponse


def _error(description: str, message: str, err_code: str) -> dict:
    return {
        "model": ErrorResponse,
        "description": description,
        "content": {
            "application/json": {
                "example": {
                    "status": "failure",
                    "message": message,
                    "err_code": err_code,
                }
            }
        },
    }


RATE_LIMITED = _error(
    "Too many requests", "Too many requests. Please slow down.", "rate_limit_exceeded"
)
REFRESH_REQUIRED = _error(
    "Missing, expired or already used refresh token",
    "Invalid token or token expired",
    "invalid_token",
)
DISABLED = _error(
    "Account disabled",
    "Your account has been disabled. Please contact support for assistance",
    "forbidden",
)

REFRESH_TOKEN_RESPONSES = {401: REFRESH_REQUIRED, 403: DISABLED, 429: RATE_LIMITED}
LOGOUT_RESPONSES = {401: REFRESH_REQUIRED}
LOGOUT_ALL_RESPONSES = {
    401: _error("Not authenticated", "Not authenticated", "unauthorized")
}
EXCHANGE_RESPONSES = {
    401: _error(
        "Unknown, expired or used code",
        "This sign-in code is invalid or has expired",
        "invalid_login_code",
    ),
    429: RATE_LIMITED,
}
GOOGLE_RESPONSES = {
    302: {"description": "Redirect to Google's authorisation page"},
    429: RATE_LIMITED,
}
