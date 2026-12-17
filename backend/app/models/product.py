from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.category import Category
from app.models.supplier import Supplier


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "cost_price >= 0",
            name="chk_products_cost_price",
        ),
        CheckConstraint(
            "selling_price >= 0",
            name="chk_products_selling_price",
        ),
        CheckConstraint(
            "quantity_on_hand >= 0",
            name="ck_products_quantity_on_hand_nonnegative",
        ),
        CheckConstraint(
            "minimum_stock_level >= 0",
            name="ck_products_minimum_stock_level_nonnegative",
        ),
        Index(
            "uq_products_sku_ci",
            func.lower(text("sku")),
            unique=True,
        ),
        Index("uq_products_qr_token", "qr_token", unique=True),
        Index("ix_products_category_id", "category_id"),
        Index("ix_products_supplier_id", "supplier_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sku: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    legacy_category: Mapped[str] = mapped_column(
        "category",
        String(100),
        nullable=False,
    )
    category_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "categories.id",
            name="fk_products_category",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    supplier_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "suppliers.id",
            name="fk_products_supplier",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    category: Mapped[Category] = relationship(
        "Category",
        back_populates="products",
        passive_deletes="all",
    )
    supplier: Mapped[Supplier | None] = relationship(
        "Supplier",
        back_populates="products",
        passive_deletes="all",
    )
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    selling_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )
    quantity_on_hand: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    minimum_stock_level: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    qr_token: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        default=lambda: str(uuid4()),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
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

    @property
    def category_name(self) -> str:
        return self.category.name

    @property
    def supplier_name(self) -> str | None:
        return self.supplier.name if self.supplier is not None else None
