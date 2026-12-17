from datetime import datetime
from enum import Enum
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
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.inventory_movement import InventoryMovement


class SalesOrderStatus(str, Enum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"


class SalesOrder(Base):
    __tablename__ = "internal_sales_orders"
    __table_args__ = (
        UniqueConstraint("order_number", name="uq_internal_sales_orders_number"),
        CheckConstraint(
            "status IN ('DRAFT', 'CONFIRMED', 'CANCELLED')",
            name="ck_internal_sales_orders_status",
        ),
        Index(
            "ix_internal_sales_orders_status_created",
            "status",
            "created_at",
        ),
        Index(
            "ix_internal_sales_orders_creator_created",
            "created_by",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    order_number: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_internal_sales_orders_creator"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SalesOrderStatus.DRAFT.value,
        server_default=SalesOrderStatus.DRAFT.value,
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    confirmed_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_internal_sales_orders_confirmer"),
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_internal_sales_orders_canceller"),
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)

    items: Mapped[list["SalesOrderItem"]] = relationship(
        back_populates="order",
        order_by="SalesOrderItem.id",
    )
    inventory_movements: Mapped[list["InventoryMovement"]] = relationship(
        back_populates="sales_order",
        passive_deletes="all",
    )

    @property
    def total_quantity(self) -> int:
        return sum(item.quantity for item in self.items)


class SalesOrderItem(Base):
    __tablename__ = "internal_sales_order_items"
    __table_args__ = (
        UniqueConstraint(
            "order_id",
            "product_id",
            name="uq_internal_sales_order_items_product",
        ),
        CheckConstraint(
            "quantity > 0",
            name="ck_internal_sales_order_items_quantity",
        ),
        Index("ix_internal_sales_order_items_product", "product_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "internal_sales_orders.id",
            name="fk_internal_sales_order_items_order",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "products.id",
            name="fk_internal_sales_order_items_product",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    product_name_snapshot: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    product_sku_snapshot: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped[SalesOrder] = relationship(back_populates="items")
