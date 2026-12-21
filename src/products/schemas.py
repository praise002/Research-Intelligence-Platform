from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.schemas import PublicId
from src.utils.text import clean_name, clean_web_address, remove_control_characters

DESCRIPTION_MAX = 1000


def _clean_description(value: str | None) -> str | None:
    """1 to 1000 characters after trimming; null clears it."""
    if value is None:
        return None
    value = remove_control_characters(value).strip()
    if not value:
        raise ValueError("Description cannot be blank")
    if len(value) > DESCRIPTION_MAX:
        raise ValueError(f"Description can be at most {DESCRIPTION_MAX} characters")
    return value


def _clean_website(value: str | None) -> str | None:
    return None if value is None else clean_web_address(value)


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    website: str | None = None
    description: str | None = None

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("website")
    @classmethod
    def clean_website(cls, v: str | None) -> str | None:
        return _clean_website(v)

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: str | None) -> str | None:
        return _clean_description(v)


class ProductUpdate(BaseModel):
    """A field may be left out. Only the website and description may be null."""

    name: str | None = Field(default=None, min_length=1, max_length=50)
    website: str | None = None
    description: str | None = None

    @field_validator("name")
    @classmethod
    def name_must_not_be_null(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("Name cannot be null")
        return clean_name(v)

    @field_validator("website")
    @classmethod
    def clean_website(cls, v: str | None) -> str | None:
        return _clean_website(v)

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: str | None) -> str | None:
        return _clean_description(v)


class ProductRead(BaseModel):
    id: PublicId
    name: str
    website: str | None
    description: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
