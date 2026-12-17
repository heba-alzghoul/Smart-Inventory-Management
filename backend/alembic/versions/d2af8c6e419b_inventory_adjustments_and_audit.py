"""Add inventory adjustments, stock snapshots, and sales-order links.

Revision ID: d2af8c6e419b
Revises: a47c91de503b
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2af8c6e419b"
down_revision: Union[str, None] = "a47c91de503b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_MOVEMENT_TYPES = (
    "'IN', 'OUT', 'RETURN', 'ADJUSTMENT_IN', 'ADJUSTMENT_OUT', 'ADJUSTMENT'"
)
_LEGACY_MOVEMENT_TYPES = (
    "'IN', 'OUT', 'RETURN', 'ADJUSTMENT_IN', 'ADJUSTMENT_OUT'"
)


def upgrade() -> None:
    op.add_column(
        "inventory_movements",
        sa.Column("sales_order_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "inventory_movements",
        sa.Column("quantity_before", sa.Integer(), nullable=True),
    )
    op.add_column(
        "inventory_movements",
        sa.Column("quantity_after", sa.Integer(), nullable=True),
    )

    op.execute(
        sa.text("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1
                    FROM inventory_movements AS movement
                    LEFT JOIN internal_sales_orders AS sales_order
                      ON sales_order.id = movement.reference_id
                    WHERE movement.reference_type = 'INTERNAL_SALES_ORDER'
                      AND sales_order.id IS NULL
                ) THEN
                    RAISE EXCEPTION
                        'Cannot link inventory movements with missing sales orders.';
                END IF;

                IF EXISTS (
                    SELECT 1
                    FROM inventory_movements
                    WHERE reference_type = 'INTERNAL_SALES_ORDER'
                      AND movement_type != 'OUT'
                ) THEN
                    RAISE EXCEPTION
                        'Cannot link a non-OUT movement to a sales order.';
                END IF;

                IF EXISTS (
                    SELECT 1
                    FROM inventory_movements
                    WHERE reference_type = 'INTERNAL_SALES_ORDER'
                    GROUP BY reference_id, product_id
                    HAVING count(*) > 1
                ) THEN
                    RAISE EXCEPTION
                        'Cannot enforce unique order movements while duplicate history exists.';
                END IF;
            END;
            $$;
        """)
    )
    op.execute(
        sa.text("""
            UPDATE inventory_movements
            SET sales_order_id = reference_id
            WHERE reference_type = 'INTERNAL_SALES_ORDER'
        """)
    )

    op.drop_constraint(
        "chk_movement_type",
        "inventory_movements",
        type_="check",
    )
    op.create_check_constraint(
        "chk_movement_type",
        "inventory_movements",
        f"movement_type IN ({_MOVEMENT_TYPES})",
    )
    op.create_check_constraint(
        "ck_inventory_movements_snapshot_pair",
        "inventory_movements",
        "(quantity_before IS NULL AND quantity_after IS NULL) OR "
        "(quantity_before IS NOT NULL AND quantity_after IS NOT NULL "
        "AND quantity_before >= 0 AND quantity_after >= 0)",
    )
    op.create_check_constraint(
        "ck_inventory_movements_snapshot_delta",
        "inventory_movements",
        "(quantity_before IS NULL AND quantity_after IS NULL) OR "
        "(movement_type IN ('OUT', 'ADJUSTMENT_OUT') "
        "AND quantity_before - quantity_after = quantity) OR "
        "(movement_type IN ('IN', 'RETURN', 'ADJUSTMENT_IN') "
        "AND quantity_after - quantity_before = quantity) OR "
        "(movement_type = 'ADJUSTMENT' "
        "AND abs(quantity_after - quantity_before) = quantity)",
    )
    op.create_check_constraint(
        "ck_inventory_movements_adjustment_reason",
        "inventory_movements",
        "movement_type != 'ADJUSTMENT' OR "
        "(notes IS NOT NULL AND length(trim(notes)) > 0)",
    )
    op.create_check_constraint(
        "ck_inventory_movements_sales_order_type",
        "inventory_movements",
        "sales_order_id IS NULL OR movement_type = 'OUT'",
    )
    op.create_foreign_key(
        "fk_inventory_movements_sales_order",
        "inventory_movements",
        "internal_sales_orders",
        ["sales_order_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "idx_inventory_movements_type_date",
        "inventory_movements",
        ["movement_type", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_inventory_movements_sales_order_id",
        "inventory_movements",
        ["sales_order_id"],
        unique=False,
    )
    op.create_index(
        "uq_inventory_movements_sales_order_product",
        "inventory_movements",
        ["sales_order_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("sales_order_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.execute(
        sa.text("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1
                    FROM inventory_movements
                    WHERE quantity_before IS NOT NULL
                       OR quantity_after IS NOT NULL
                ) THEN
                    RAISE EXCEPTION
                        'Cannot downgrade while movement stock snapshots exist.';
                END IF;

                IF EXISTS (
                    SELECT 1
                    FROM inventory_movements
                    WHERE movement_type = 'ADJUSTMENT'
                ) THEN
                    RAISE EXCEPTION
                        'Cannot downgrade while unified adjustment movements exist.';
                END IF;
            END;
            $$;
        """)
    )
    op.execute(
        sa.text("""
            UPDATE inventory_movements
            SET reference_type = 'INTERNAL_SALES_ORDER',
                reference_id = sales_order_id
            WHERE sales_order_id IS NOT NULL
        """)
    )
    op.drop_index(
        "uq_inventory_movements_sales_order_product",
        table_name="inventory_movements",
    )
    op.drop_index(
        "idx_inventory_movements_sales_order_id",
        table_name="inventory_movements",
    )
    op.drop_index(
        "idx_inventory_movements_type_date",
        table_name="inventory_movements",
    )
    op.drop_constraint(
        "fk_inventory_movements_sales_order",
        "inventory_movements",
        type_="foreignkey",
    )
    op.drop_constraint(
        "ck_inventory_movements_sales_order_type",
        "inventory_movements",
        type_="check",
    )
    op.drop_constraint(
        "ck_inventory_movements_adjustment_reason",
        "inventory_movements",
        type_="check",
    )
    op.drop_constraint(
        "ck_inventory_movements_snapshot_delta",
        "inventory_movements",
        type_="check",
    )
    op.drop_constraint(
        "ck_inventory_movements_snapshot_pair",
        "inventory_movements",
        type_="check",
    )
    op.drop_constraint(
        "chk_movement_type",
        "inventory_movements",
        type_="check",
    )
    op.create_check_constraint(
        "chk_movement_type",
        "inventory_movements",
        f"movement_type IN ({_LEGACY_MOVEMENT_TYPES})",
    )
    op.drop_column("inventory_movements", "quantity_after")
    op.drop_column("inventory_movements", "quantity_before")
    op.drop_column("inventory_movements", "sales_order_id")
