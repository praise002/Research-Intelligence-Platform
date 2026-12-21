"""Response envelopes and pagination shared by every domain."""

from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field

T = TypeVar("T")


def _public(attribute: str, name: str) -> object:
    """Read from a record's `attribute`; shown, and accepted, as `name`."""
    return Annotated[UUID, Field(validation_alias=AliasChoices(attribute, name))]


PublicId = _public("uuid", "id")
PublicUserId = _public("user_uuid", "user_id")
PublicCompetitorId = _public("competitor_uuid", "competitor_id")
PublicProductId = _public("product_uuid", "product_id")


class ApiResponse(BaseModel, Generic[T]):
    status: Literal["success"] = "success"
    message: str
    data: T | None = None


class PageMeta(BaseModel):
    total: int
    limit: int
    offset: int


class PaginatedResponse(BaseModel, Generic[T]):
    status: Literal["success"] = "success"
    message: str
    data: list[T]
    meta: PageMeta


class PageParams(BaseModel):
    """Query parameters of every list endpoint."""

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class ErrorResponse(BaseModel):
    status: Literal["failure"] = "failure"
    message: str
    err_code: str


class ValidationErrorResponse(BaseModel):
    status: Literal["failure"] = "failure"
    message: str = "Validation error"
    err_code: str = "validation_error"
    errors: dict[str, str]  # {"name": "String should have at least 1 character"}
