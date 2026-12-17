"""Add managed fields to existing categories and suppliers tables.

Revision ID: 6b83d4a19e27
Revises: 9d5a41c7b2e8
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6b83d4a19e27"
down_revision: Union[str, None] = "9d5a41c7b2e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "categories",
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.add_column(
        "categories",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=False),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.add_column(
        "suppliers",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=False),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("suppliers", "updated_at")
    op.drop_column("categories", "updated_at")
    op.drop_column("categories", "is_active")
