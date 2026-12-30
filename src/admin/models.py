from datetime import datetime

from sqlalchemy import Column, DateTime, func
from sqlmodel import Field

from src.db.keys import Keyed


class AdminUser(Keyed, table=True):
    """Staff accounts, apart from users. Created only by scripts/create_superuser.py."""

    __tablename__ = "admin_user"

    email: str = Field(unique=True, max_length=255)
    name: str = Field(max_length=100)
    password_hash: str = Field(max_length=255)
    is_superuser: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    is_active: bool = Field(default=True, sa_column_kwargs={"server_default": "true"})
    last_login_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True), server_default=func.now(), nullable=False
        ),
    )
