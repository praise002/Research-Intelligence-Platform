from datetime import datetime

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
)

from src.competitors.enums import DiscoveryStatus, SourceType
from src.schemas import PublicId
from src.utils.text import remove_control_characters


class CompetitorBase(BaseModel):
    name: str
    main_url: str


def _clean_name(value: str) -> str:
    value = remove_control_characters(value).strip()
    if not value:
        raise ValueError("Name cannot be blank")
    return value


def _clean_url(value: str) -> str:
    value = value.strip().rstrip("/")
    if not value:
        raise ValueError("URL cannot be blank")
    # Add https:// if no scheme provided so grey.com becomes https://grey.com
    if not value.startswith(("http://", "https://")):
        value = f"https://{value}"
    try:
        HttpUrl(value)
    except ValueError as exc:
        raise ValueError(
            "Please provide a valid URL e.g. grey.com or https://grey.com"
        ) from exc
    return value


class CompetitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    main_url: str = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("main_url")
    @classmethod
    def clean_and_validate_url(cls, v: str) -> str:
        return _clean_url(v)


class CompetitorUpdate(BaseModel):
    """A field may be left out, but not set to null."""

    name: str | None = Field(default=None, min_length=1, max_length=50)
    main_url: str | None = Field(default=None, min_length=1)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("Name cannot be null")
        return _clean_name(v)

    @field_validator("main_url")
    @classmethod
    def clean_and_validate_url(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("URL cannot be null")
        return _clean_url(v)


class CompetitorSourceRead(BaseModel):
    """Embedded inside CompetitorRead. Not a standalone endpoint."""

    id: PublicId
    url: str
    source_type: SourceType
    last_scraped_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompetitorSummary(BaseModel):
    """
    Lightweight read — used in list responses and embedded in
    AlertSummary, AlertRead, ReportSummary, ReportRead, JobRead.
    """

    id: PublicId
    name: str
    main_url: str
    discovery_status: DiscoveryStatus
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompetitorRead(CompetitorBase):
    """GET /competitors/{id} — full detail with discovered sources."""

    id: PublicId
    discovery_status: DiscoveryStatus
    created_at: datetime
    # The model calls this relationship `competitor_sources`.
    sources: list[CompetitorSourceRead] = Field(
        validation_alias=AliasChoices("competitor_sources", "sources")
    )

    model_config = ConfigDict(from_attributes=True)
