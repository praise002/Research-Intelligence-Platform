"""every competitor belongs to a product (spec 015.2)

Each user who has competitors gets one product, named from their company (or
"My product"), and every competitor is attached to it. The unique name moves
from the user to the product.

The downgrade puts the name back under the user. It fails if two of a user's
competitors now share a name under different products: rename one first.

Revision ID: b7d9f1c3e5a8
Revises: a6c8e0b2d4f7
Create Date: 2026-12-21 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d9f1c3e5a8"
down_revision: str | None = "a6c8e0b2d4f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The product's name: the company, cut to the 50 characters a name may have.
NAME = "left(coalesce(nullif(trim(u.company), ''), 'My product'), 50)"


def upgrade() -> None:
    op.add_column("competitor", sa.Column("product_id", sa.BigInteger(), nullable=True))
    op.execute(
        f"""
        INSERT INTO product (uuid, user_id, name)
        SELECT gen_random_uuid(), u.id, {NAME}
        FROM "user" u
        WHERE EXISTS (SELECT 1 FROM competitor c WHERE c.user_id = u.id)
        ON CONFLICT (user_id, name) DO NOTHING
        """
    )
    op.execute(
        f"""
        UPDATE competitor c SET product_id = p.id
        FROM "user" u, product p
        WHERE u.id = c.user_id AND p.user_id = u.id AND p.name = {NAME}
        """
    )
    op.alter_column("competitor", "product_id", nullable=False)
    op.create_foreign_key(
        "competitor_product_id_fkey", "competitor", "product", ["product_id"], ["id"]
    )
    op.create_index("competitor_product_id_idx", "competitor", ["product_id"])
    op.drop_constraint("competitor_user_id_name_key", "competitor", type_="unique")
    op.create_unique_constraint(
        "competitor_product_id_name_key", "competitor", ["product_id", "name"]
    )


def downgrade() -> None:
    op.drop_constraint("competitor_product_id_name_key", "competitor", type_="unique")
    op.create_unique_constraint(
        "competitor_user_id_name_key", "competitor", ["user_id", "name"]
    )
    op.drop_index("competitor_product_id_idx", table_name="competitor")
    op.drop_constraint("competitor_product_id_fkey", "competitor", type_="foreignkey")
    op.drop_column("competitor", "product_id")
