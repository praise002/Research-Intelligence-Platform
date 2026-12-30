"""Password rules, and hashing kept off the event loop."""

import asyncio
import re
from functools import cache

from zxcvbn import zxcvbn

from src.auth.security import hash_password, verify_password

MIN_LENGTH = 8
MAX_LENGTH = 64
MIN_STRENGTH = 3  # zxcvbn's score, 0 to 4

_CHARACTERS = re.compile(r"^(?=.*[A-Z])(?=.*[a-z])(?=.*\d)(?=.*[^A-Za-z0-9\s]).+$")


def check_strength(value: str) -> str:
    """Raises ValueError, which schema validation turns into a 422."""
    if not _CHARACTERS.match(value):
        raise ValueError(
            "Password needs an upper case letter, a lower case letter, a digit "
            "and a symbol"
        )
    if zxcvbn(value)["score"] < MIN_STRENGTH:
        raise ValueError("Password is too easy to guess. Choose a stronger one")
    return value


@cache
def _dummy_hash() -> str:
    return hash_password("no account has this password")


async def hash_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


async def matches(password: str, password_hash: str | None) -> bool:
    """
    Takes as long for a missing hash as for a real one, so the response time
    does not show whether an account exists.
    """

    def check() -> bool:
        if password_hash is None:
            verify_password(password, _dummy_hash())
            return False
        return verify_password(password, password_hash)

    return await asyncio.to_thread(check)
