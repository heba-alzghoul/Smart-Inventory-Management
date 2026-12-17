from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.sales_order import SalesOrder


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="chk_movement_quantity",
        ),
        CheckConstraint(
            "movement_type IN ('IN', 'OUT', 'RETURN', 'ADJUSTMENT_IN', "
            "'ADJUSTMENT_OUT', 'ADJUSTMENT')",
            name="chk_movement_type",
        ),
        CheckConstraint(
            "(quantity_before IS NULL AND quantity_after IS NULL) OR "
            "(quantity_before IS NOT NULL AND quantity_after IS NOT NULL "
            "AND quantity_before >= 0 AND quantity_after >= 0)",
            name="ck_inventory_movements_snapshot_pair",
        ),
        CheckConstraint(
            "(quantity_before IS NULL AND quantity_after IS NULL) OR "
            "(movement_type IN ('OUT', 'ADJUSTMENT_OUT') "
            "AND quantity_before - quantity_after = quantity) OR "
            "(movement_type IN ('IN', 'RETURN', 'ADJUSTMENT_IN') "
            "AND quantity_after - quantity_before = quantity) OR "
            "(movement_type = 'ADJUSTMENT' "
            "AND abs(quantity_after - quantity_before) = quantity)",
            name="ck_inventory_movements_snapshot_delta",
        ),
        CheckConstraint(
            "movement_type != 'ADJUSTMENT' OR "
            "(notes IS NOT NULL AND length(trim(notes)) > 0)",
            name="ck_inventory_movements_adjustment_reason",
        ),
        CheckConstraint(
            "sales_order_id IS NULL OR movement_type = 'OUT'",
            name="ck_inventory_movements_sales_order_type",
        ),
        Index(
            "idx_inventory_movements_product_date",
            "product_id",
            "created_at",
        ),
        Index("idx_inventory_movements_user_id", "user_id"),
        Index(
            "idx_inventory_movements_type_date",
            "movement_type",
            "created_at",
        ),
        Index("idx_inventory_movements_sales_order_id", "sales_order_id"),
        Index(
            "uq_inventory_movements_sales_order_product",
            "sales_order_id",
            "product_id",
            unique=True,
            postgresql_where=text("sales_order_id IS NOT NULL"),
            sqlite_where=text("sales_order_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    product_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("products.id", name="fk_movements_product"),
        nullable=False,
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_movements_user"),
    )
    sales_order_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "internal_sales_orders.id",
            name="fk_inventory_movements_sales_order",
            ondelete="RESTRICT",
        ),
    )
    movement_type: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_before: Mapped[int | None] = mapped_column(Integer)
    quantity_after: Mapped[int | None] = mapped_column(Integer)
    reference_type: Mapped[str | None] = mapped_column(String(50))
    reference_id: Mapped[int | None] = mapped_column(BigInteger)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
        server_default=func.now(),
    )
    sales_order: Mapped[SalesOrder | None] = relationship(
        "SalesOrder",
        back_populates="inventory_movements",
    )

    @property
    def quantity_delta(self) -> int | None:
        if self.quantity_before is None or self.quantity_after is None:
            return None
        return self.quantity_after - self.quantity_before
