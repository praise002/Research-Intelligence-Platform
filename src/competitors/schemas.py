import uuid
from datetime import datetime

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from src.competitors.enums import DiscoveryStatus, SourceType
from src.schemas import PublicId, PublicProductId
from src.utils.text import clean_name, clean_web_address


class CompetitorBase(BaseModel):
    name: str
    main_url: str


class CompetitorCreate(BaseModel):
    product_id: uuid.UUID  # the product it is tracked against
    name: str = Field(min_length=1, max_length=50)
    main_url: str = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("main_url")
    @classmethod
    def clean_and_validate_url(cls, v: str) -> str:
        return clean_web_address(v)


class CompetitorUpdate(BaseModel):
    """A field may be left out, but not set to null."""

    name: str | None = Field(default=None, min_length=1, max_length=50)
    main_url: str | None = Field(default=None, min_length=1)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("Name cannot be null")
        return clean_name(v)

    @field_validator("main_url")
    @classmethod
    def clean_and_validate_url(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("URL cannot be null")
        return clean_web_address(v)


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
    product_id: PublicProductId
    product_name: str  # which product the report is written for
    name: str
    main_url: str
    discovery_status: DiscoveryStatus
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompetitorRead(CompetitorBase):
    """GET /competitors/{id} — full detail with discovered sources."""

    id: PublicId
    product_id: PublicProductId
    discovery_status: DiscoveryStatus
    created_at: datetime
    # The model calls this relationship `competitor_sources`.
    sources: list[CompetitorSourceRead] = Field(
        validation_alias=AliasChoices("competitor_sources", "sources")
    )

    model_config = ConfigDict(from_attributes=True)
