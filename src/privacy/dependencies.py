"""Dependencies for the data-rights routes."""

from src.privacy.service import AccountService


def get_account_service() -> AccountService:
    return AccountService()
