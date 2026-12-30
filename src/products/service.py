"""Business logic for the user's own products (spec 015)."""

import asyncio
import uuid

from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.auth.repository import AuthRepository
from src.competitors.repository import CompetitorRepository
from src.custom_logging import get_logger
from src.exceptions import NotFound
from src.plans.pipes import limits_for
from src.products.exceptions import (
    ProductAlreadyExists,
    ProductHasCompetitors,
    ProductLimitReached,
    UnsafeProductWebsite,
)
from src.products.models import PRODUCT_NAME_CONSTRAINT, Product
from src.products.repository import ProductRepository
from src.providers.safe_http import Resolver, UnsafeUrlError, check_url, resolve_host

log = get_logger(__name__)


class ProductService:
    def __init__(
        self,
        repo: ProductRepository | None = None,
        user_repo: AuthRepository | None = None,
        competitor_repo: CompetitorRepository | None = None,
        resolver: Resolver = resolve_host,
    ) -> None:
        self.repo = repo or ProductRepository()
        self.user_repo = user_repo or AuthRepository()
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.resolver = resolver

    async def list_products(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Product], int]:
        items = await self.repo.list_by_user(user_id, limit, offset, session)
        return items, await self.repo.count_by_user(user_id, session)

    async def get_owned(
        self, product_id: uuid.UUID, user_id: int, session: AsyncSession
    ) -> Product:
        """Another user's product is "not found", so IDs cannot be probed."""
        product = await self.repo.get_by_uuid(product_id, session)
        if not product or product.user_id != user_id:
            raise NotFound("Product not found")
        return product

    async def add_product(
        self, user_id: int, fields: dict, session: AsyncSession
    ) -> Product:
        if fields.get("website"):
            await self._ensure_public(fields["website"])
        if await self.repo.get_by_name_and_user(user_id, fields["name"], session):
            raise ProductAlreadyExists()
        await self._ensure_room(user_id, session)
        try:
            product = await self.repo.create(
                Product(user_id=user_id, **fields), session
            )
        except IntegrityError as exc:
            await self._raise_if_name_taken(exc, session)
        await record_user_action(session, user_id, UserAction.product_created, product)
        await session.commit()
        return product

    async def update_product(
        self, product: Product, updates: dict, session: AsyncSession
    ) -> Product:
        """Only the fields sent change; a change that changes nothing leaves no row."""
        changed = [
            name for name, value in updates.items() if getattr(product, name) != value
        ]
        if updates.get("website") and "website" in changed:
            await self._ensure_public(updates["website"])
        if "name" in changed and await self.repo.get_by_name_and_user(
            product.user_id, updates["name"], session
        ):
            raise ProductAlreadyExists()
        try:
            await self.repo.update(product, updates, session)
        except IntegrityError as exc:
            await self._raise_if_name_taken(exc, session)
        if changed:
            await record_user_action(
                session, product.user_id, UserAction.product_updated, product, changed
            )
        await session.commit()
        return product

    async def delete_product(self, product: Product, session: AsyncSession) -> None:
        """Refused while competitors are tracked against it (R-PRD-6)."""
        product_id, public_id = product.id, product.uuid
        # Held until the commit, so no competitor can be added meanwhile.
        locked = await self.repo.lock(public_id, session)
        if locked is None:
            raise NotFound("Product not found")
        if await self.competitor_repo.count_by_product(product_id, session):
            raise ProductHasCompetitors()
        await record_user_action(
            session, product.user_id, UserAction.product_deleted, product
        )
        await self.repo.delete(product, session)
        await session.commit()

    async def _ensure_room(self, user_id: int, session: AsyncSession) -> None:
        """The user's row stays locked until the product is committed."""
        user = await self.user_repo.lock(user_id, session)
        if user is None:
            raise NotFound("User not found")
        allowed = limits_for(user.plan).products
        if await self.repo.count_by_user(user_id, session) >= allowed:
            raise ProductLimitReached(
                f"Your plan allows {allowed} products. Delete one to add another"
            )

    async def _ensure_public(self, url: str) -> None:
        try:
            await asyncio.to_thread(check_url, url, self.resolver)
        except UnsafeUrlError as exc:
            log.warning("product.website_rejected", reason=str(exc))
            raise UnsafeProductWebsite() from exc

    async def _raise_if_name_taken(self, exc: IntegrityError, session: AsyncSession):
        """The database constraint decides when two requests pass the check together."""
        await session.rollback()
        if PRODUCT_NAME_CONSTRAINT in str(exc.orig):
            raise ProductAlreadyExists() from exc
        raise exc
