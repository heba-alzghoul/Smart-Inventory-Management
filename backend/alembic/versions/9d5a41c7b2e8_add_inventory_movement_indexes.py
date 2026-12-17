"""Add inventory movement indexes.

Revision ID: 9d5a41c7b2e8
Revises: c7bac881ec22
"""
from typing import Sequence, Union

from alembic import op


revision: str = "9d5a41c7b2e8"
down_revision: Union[str, None] = "c7bac881ec22"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "idx_inventory_movements_product_date",
        "inventory_movements",
        ["product_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_inventory_movements_user_id",
        "inventory_movements",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "idx_inventory_movements_user_id",
        table_name="inventory_movements",
    )
    op.drop_index(
        "idx_inventory_movements_product_date",
        table_name="inventory_movements",
    )
