"""
Dependencies for product routes. `valid_product_id` returns 404 both for a
missing product and for another user's.
"""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies import get_current_user
from src.auth.models import User
from src.db.database import get_session
from src.products.models import Product
from src.products.service import ProductService


def get_product_service() -> ProductService:
    return ProductService()


async def valid_product_id(
    product_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[ProductService, Depends(get_product_service)],
) -> Product:
    return await service.get_owned(product_id, current_user.id, session)
