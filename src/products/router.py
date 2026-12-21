from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.products.dependencies import get_product_service, valid_product_id
from src.products.models import Product
from src.products.schemas import ProductCreate, ProductRead, ProductUpdate
from src.products.service import ProductService
from src.schemas import (
    ApiResponse,
    ErrorResponse,
    PageMeta,
    PageParams,
    PaginatedResponse,
    ValidationErrorResponse,
)

router = APIRouter()

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Service = Annotated[ProductService, Depends(get_product_service)]
Owned = Annotated[Product, Depends(valid_product_id)]

_auth_errors = {
    401: {"model": ErrorResponse, "description": "Not authenticated or invalid token"}
}
_one_errors = {
    **_auth_errors,
    404: {"model": ErrorResponse, "description": "Product not found"},
    422: {"model": ValidationErrorResponse, "description": "Validation error"},
}
_conflict = {
    409: {"model": ErrorResponse, "description": "Name already used, or plan limit"}
}


@router.get(
    "",
    response_model=PaginatedResponse[ProductRead],
    summary="List my products",
    description="Products of the signed-in user, oldest first.",
    responses=_auth_errors,
)
async def list_products(
    params: Annotated[PageParams, Query()],
    current_user: CurrentUser,
    session: Session,
    service: Service,
) -> PaginatedResponse[ProductRead]:
    items, total = await service.list_products(
        current_user.id, params.limit, params.offset, session
    )
    return PaginatedResponse(
        message="Products retrieved",
        data=[ProductRead.model_validate(item) for item in items],
        meta=PageMeta(total=total, limit=params.limit, offset=params.offset),
    )


@router.post(
    "",
    response_model=ApiResponse[ProductRead],
    status_code=status.HTTP_201_CREATED,
    summary="Add a product",
    description=(
        "A product of yours that competitors are tracked against. The website, "
        "if given, must be a public website; the description is 1 to 1000 "
        "characters. A free plan allows 1 product and a paid plan 5."
    ),
    responses={**_auth_errors, **_conflict, 422: _one_errors[422]},
)
async def add_product(
    body: ProductCreate, current_user: CurrentUser, session: Session, service: Service
) -> ApiResponse[ProductRead]:
    product = await service.add_product(current_user.id, body.model_dump(), session)
    return ApiResponse(
        message="Product added", data=ProductRead.model_validate(product)
    )


@router.get(
    "/{product_id}",
    response_model=ApiResponse[ProductRead],
    summary="Get a product",
    description="One product of the signed-in user.",
    responses=_one_errors,
)
async def get_product(product: Owned) -> ApiResponse[ProductRead]:
    return ApiResponse(
        message="Product retrieved", data=ProductRead.model_validate(product)
    )


@router.patch(
    "/{product_id}",
    response_model=ApiResponse[ProductRead],
    summary="Update a product",
    description=(
        "Changes only the fields sent. `null` clears the website or the "
        "description; the name cannot be cleared."
    ),
    responses={**_one_errors, **_conflict},
)
async def update_product(
    product: Owned, body: ProductUpdate, session: Session, service: Service
) -> ApiResponse[ProductRead]:
    updated = await service.update_product(
        product, body.model_dump(exclude_unset=True), session
    )
    return ApiResponse(
        message="Product updated", data=ProductRead.model_validate(updated)
    )


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a product",
    description="Removes the product.",
    responses=_one_errors,
)
async def delete_product(product: Owned, session: Session, service: Service) -> None:
    await service.delete_product(product, session)
