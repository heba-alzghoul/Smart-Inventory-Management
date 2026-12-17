"""Use managed categories and suppliers for products.

Revision ID: a47c91de503b
Revises: 6b83d4a19e27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a47c91de503b"
down_revision: Union[str, None] = "6b83d4a19e27"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CATEGORY_NAME_SQL = """
CASE
    WHEN products.category IS NULL
      OR products.category ~ '^[[:space:]]*$'
    THEN 'Uncategorized'
    ELSE products.category
END
"""


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("category_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "products",
        sa.Column("supplier_id", sa.BigInteger(), nullable=True),
    )

    op.execute(
        sa.text("""
            INSERT INTO categories (name)
            SELECT DISTINCT
                CASE
                    WHEN category IS NULL
                      OR category ~ '^[[:space:]]*$'
                    THEN 'Uncategorized'
                    ELSE category
                END
            FROM products
            ON CONFLICT ON CONSTRAINT categories_name_key DO NOTHING
        """)
    )
    op.execute(
        sa.text(f"""
            UPDATE products
            SET category_id = categories.id
            FROM categories
            WHERE categories.name = {_CATEGORY_NAME_SQL}
        """)
    )
    op.execute(
        sa.text("""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM products WHERE category_id IS NULL) THEN
                    RAISE EXCEPTION
                        'Product category backfill left unassigned products.';
                END IF;
            END;
            $$
        """)
    )
    op.alter_column(
        "products",
        "category_id",
        existing_type=sa.BigInteger(),
        nullable=False,
    )
    op.create_foreign_key(
        "fk_products_category",
        "products",
        "categories",
        ["category_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_products_supplier",
        "products",
        "suppliers",
        ["supplier_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_index("ix_products_category", table_name="products")
    op.create_index(
        "ix_products_category_id",
        "products",
        ["category_id"],
        unique=False,
    )
    op.create_index(
        "ix_products_supplier_id",
        "products",
        ["supplier_id"],
        unique=False,
    )


def downgrade() -> None:
    op.execute(
        sa.text("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM products WHERE supplier_id IS NOT NULL
                ) THEN
                    RAISE EXCEPTION
                        'Cannot downgrade while products have supplier assignments.';
                END IF;
            END;
            $$
        """)
    )
    op.drop_index("ix_products_supplier_id", table_name="products")
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_constraint("fk_products_supplier", "products", type_="foreignkey")
    op.drop_constraint("fk_products_category", "products", type_="foreignkey")
    op.create_index(
        "ix_products_category",
        "products",
        ["category"],
        unique=False,
    )
    op.drop_column("products", "supplier_id")
    op.drop_column("products", "category_id")
