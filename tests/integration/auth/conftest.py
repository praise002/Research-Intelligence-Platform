"""`src` is imported inside fixtures: this file can load before the test settings."""

import pytest


@pytest.fixture
def google_user() -> dict:
    return {
        "sub": "google-123",
        "email": "Mary.Jane@Example.com",
        "given_name": "Mary Jane",
        "email_verified": True,
    }


@pytest.fixture
def google_signin(app, google_user: dict):
    """Replace the call to Google; the test chooses what Google returns."""
    from src.auth.dependencies import get_google_user

    app.dependency_overrides[get_google_user] = lambda: google_user
    return google_user


@pytest.fixture
async def tokens(redis_client, current_user) -> dict:
    from src.auth.redis import RedisService
    from src.auth.service import AuthService

    return await AuthService().create_token_pair(
        current_user, RedisService(redis_client)
    )
