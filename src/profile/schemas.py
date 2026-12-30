from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from src.auth.enums import UserPlan
from src.schemas import PublicId


class ProfileUpdate(BaseModel):
    """A field may be left out. Names cannot be set to null or blank."""

    first_name: str | None = Field(default=None, min_length=1, max_length=50)
    last_name: str | None = Field(default=None, max_length=50)
    company: str | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("first_name", "last_name")
    @classmethod
    def clean_name(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("Name cannot be blank")
        return value.strip()


class ProfileResponse(BaseModel):
    id: PublicId
    first_name: str
    last_name: str
    email: EmailStr
    company: str | None
    plan: UserPlan
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
