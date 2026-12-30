"""Spec 008: registration, password sign-in, reset and change."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.auth.models import User

AUTH = "/api/v1/auth"
EMAIL = "ada.new@example.com"
PASSWORD = "Tr4ffic-Lantern-Quiet!"
NEW_PASSWORD = "Gl4cier-Pepper-Orbit?"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def outbox():
    """Every email that would have been sent, as (subject, address, html)."""
    with patch("src.mail._send", new=AsyncMock()) as send:
        yield send


@pytest.fixture
def code_from(redis_client):
    async def read(purpose: str = "verify_email", email: str = EMAIL) -> int:
        return int(await redis_client.get(f"otp:{purpose}:{email}"))

    return read


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    """The limit has its own test."""

    async def allow() -> None:
        return None

    from src.auth.router import router
    from src.main import app

    for route in router.routes:
        for dependency in route.dependencies:
            if dependency.dependency.__name__ == "enforce":
                app.dependency_overrides[dependency.dependency] = allow


async def register(client: AsyncClient, password: str = PASSWORD, email=EMAIL):
    return await client.post(
        f"{AUTH}/register",
        json={"first_name": "Ada", "email": email, "password": password},
    )


async def verify(client: AsyncClient, code: int, password: str = PASSWORD):
    return await client.post(
        f"{AUTH}/verify-email",
        json={"email": EMAIL, "otp": code, "password": password},
    )


@pytest.fixture
async def account(client: AsyncClient, outbox, code_from) -> dict:
    """A registered and verified account; returns its tokens."""
    await register(client)
    response = await client.post(
        f"{AUTH}/verify-email",
        json={"email": EMAIL, "otp": await code_from(), "password": PASSWORD},
    )
    return response.json()["data"]


async def login(client: AsyncClient, password: str = PASSWORD, email: str = EMAIL):
    return await client.post(
        f"{AUTH}/login", json={"email": email, "password": password}
    )


async def test_register_emails_a_code_and_gives_no_tokens(
    client: AsyncClient, outbox, code_from
):
    response = await register(client)

    assert response.status_code == 201
    assert response.json()["data"] == {"email": EMAIL}
    subject, address, html = outbox.await_args.args[:3]
    assert (subject, address) == ("Verify your email", EMAIL)
    assert str(await code_from()) in html


async def test_login_before_verifying_is_refused(client: AsyncClient, outbox):
    await register(client)

    response = await login(client)

    assert response.status_code == 403
    assert response.json()["err_code"] == "account_not_verified"


async def test_register_verify_login(client: AsyncClient, account: dict):
    signed_in = await login(client, email=EMAIL.upper())
    profile = await client.get(
        "/api/v1/profile", headers=bearer(signed_in.json()["data"]["access"])
    )

    assert signed_in.status_code == 200
    assert profile.json()["data"]["email"] == EMAIL


async def test_password_is_stored_hashed(account: dict, db_session):
    user = (await db_session.exec(select(User).where(User.email == EMAIL))).one()

    assert user.password_hash.startswith("$argon2")


async def test_register_an_existing_account_returns_409(
    client: AsyncClient, account: dict
):
    response = await register(client)

    assert response.status_code == 409
    assert response.json()["err_code"] == "user_already_exists"


async def test_register_again_before_the_cooldown_keeps_code_and_password(
    client: AsyncClient, outbox, code_from
):
    """A code must belong to the password entered with it."""
    await register(client)
    code = await code_from()
    await register(client, NEW_PASSWORD)

    assert outbox.await_count == 1
    await verify(client, code)

    assert (await login(client)).status_code == 200
    assert (await login(client, NEW_PASSWORD)).status_code == 401


async def test_register_again_after_the_cooldown_takes_the_new_password(
    client: AsyncClient, outbox, code_from, redis_client
):
    await register(client)
    await redis_client.delete(f"otp:cooldown:{EMAIL}")
    await register(client, NEW_PASSWORD)

    await verify(client, await code_from(), NEW_PASSWORD)

    assert (await login(client, NEW_PASSWORD)).status_code == 200
    assert (await login(client)).status_code == 401


async def test_a_code_does_not_activate_someone_elses_password(
    client: AsyncClient, outbox, code_from, redis_client
):
    """
    A stranger registers the address first. The owner, registering inside the
    cooldown, holds a code that must not switch the stranger's password on.
    """
    await register(client, NEW_PASSWORD)  # the stranger
    await register(client)  # the owner: no second code yet
    code = await code_from()

    refused = await verify(client, code)

    assert refused.status_code == 400
    assert (await login(client, NEW_PASSWORD)).status_code == 403  # unverified
    await redis_client.delete(f"otp:cooldown:{EMAIL}")
    await register(client)
    assert (await verify(client, await code_from())).status_code == 200


async def test_wrong_password_does_not_count_against_the_code(
    client: AsyncClient, outbox, code_from
):
    await register(client)
    code = await code_from()
    for _ in range(6):
        await verify(client, code, NEW_PASSWORD)

    assert (await verify(client, code)).status_code == 200


@pytest.mark.parametrize(
    "password", ["short1!A", "alllowercase-123!", "NoDigitsHere!", "Password123!"]
)
async def test_weak_password_returns_422(client: AsyncClient, password: str):
    response = await register(client, password)

    assert response.status_code == 422
    assert "password" in response.json()["errors"]


async def test_five_wrong_codes_lock_out_the_right_one(
    client: AsyncClient, outbox, code_from
):
    await register(client)
    right = await code_from()
    wrong = right + 1 if right < 999_999 else right - 1
    for _ in range(5):
        await verify(client, wrong)

    response = await verify(client, right)

    assert response.status_code == 400
    assert response.json()["err_code"] == "invalid_otp"


async def test_code_works_once(client: AsyncClient, account: dict, redis_client):
    assert await redis_client.get(f"otp:verify_email:{EMAIL}") is None


async def test_resends_stop_after_three(client: AsyncClient, outbox, redis_client):
    await register(client)
    for _ in range(5):
        await redis_client.delete(f"otp:cooldown:{EMAIL}")
        await client.post(f"{AUTH}/resend-otp", json={"email": EMAIL})

    assert outbox.await_count == 4


@pytest.mark.parametrize("route", ["resend-otp", "forgot-password"])
async def test_known_and_unknown_addresses_answer_alike(
    client: AsyncClient, account: dict, route: str
):
    known = await client.post(f"{AUTH}/{route}", json={"email": EMAIL})
    unknown = await client.post(f"{AUTH}/{route}", json={"email": "nobody@example.com"})

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())


async def test_wrong_password_and_unknown_email_answer_alike(
    client: AsyncClient, account: dict
):
    wrong = await login(client, NEW_PASSWORD)
    unknown = await login(client, email="nobody@example.com")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_disabled_account_cannot_sign_in(
    client: AsyncClient, account: dict, db_session
):
    user = (await db_session.exec(select(User).where(User.email == EMAIL))).one()
    user.is_active = False
    db_session.add(user)
    await db_session.commit()

    assert (await login(client)).status_code == 403


async def reset_token(client: AsyncClient, code_from, redis_client) -> str:
    await redis_client.delete(f"otp:cooldown:{EMAIL}")
    await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    response = await client.post(
        f"{AUTH}/verify-reset-otp",
        json={"email": EMAIL, "otp": await code_from("password_reset")},
    )
    return response.json()["data"]["reset_token"]


def new_password_body(**extra) -> dict:
    return {
        "new_password": NEW_PASSWORD,
        "confirm_new_password": NEW_PASSWORD,
        **extra,
    }


async def test_reset_ends_sessions_and_the_token_works_once(
    client: AsyncClient, account: dict, code_from, redis_client
):
    token = await reset_token(client, code_from, redis_client)
    body = new_password_body(reset_token=token)

    first = await client.post(f"{AUTH}/reset-password", json=body)
    second = await client.post(f"{AUTH}/reset-password", json=body)

    assert first.status_code == 200
    assert second.status_code == 401
    old = await client.get("/api/v1/profile", headers=bearer(account["access"]))
    assert old.status_code == 401
    assert (await login(client)).status_code == 401
    assert (await login(client, NEW_PASSWORD)).status_code == 200


async def test_a_sign_up_code_cannot_reset_a_password(
    client: AsyncClient, outbox, code_from
):
    await register(client)

    response = await client.post(
        f"{AUTH}/verify-reset-otp", json={"email": EMAIL, "otp": await code_from()}
    )

    assert response.status_code == 400


async def test_change_password_ends_other_sessions(client: AsyncClient, account: dict):
    other = (await login(client)).json()["data"]

    response = await client.post(
        f"{AUTH}/change-password",
        json=new_password_body(current_password=PASSWORD),
        headers=bearer(account["access"]),
    )

    assert response.status_code == 200
    fresh = response.json()["data"]["access"]
    profile = "/api/v1/profile"
    assert (await client.get(profile, headers=bearer(fresh))).status_code == 200
    gone = await client.get(profile, headers=bearer(other["access"]))
    assert gone.status_code == 401


async def test_change_password_with_the_wrong_current_one_returns_422(
    client: AsyncClient, account: dict
):
    response = await client.post(
        f"{AUTH}/change-password",
        json=new_password_body(current_password="not-it"),
        headers=bearer(account["access"]),
    )

    assert response.status_code == 422
    assert response.json()["err_code"] == "invalid_current_password"


async def test_signing_in_restores_an_account_awaiting_erasure(
    client: AsyncClient, account: dict
):
    await client.delete("/api/v1/profile", headers=bearer(account["access"]))

    assert (await login(client)).status_code == 200
