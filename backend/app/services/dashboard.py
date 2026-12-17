from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.category import Category
from app.models.product import Product
from app.models.supplier import Supplier
from app.schemas.dashboard import (
    DashboardResponse,
    DashboardSummary,
    LowStockProduct,
    LowStockProductPage,
)


def get_dashboard(
    session: Session,
    *,
    page: int,
    page_size: int,
    search: str | None,
) -> DashboardResponse:
    active_products = Product.is_active.is_(True)
    low_stock = (
        Product.is_active.is_(True),
        Product.quantity_on_hand <= Product.minimum_stock_level,
    )

    summary_row = session.execute(
        select(
            select(func.count(Product.id))
            .where(active_products)
            .scalar_subquery()
            .label("active_product_count"),
            select(func.count(Category.id))
            .where(Category.is_active.is_(True))
            .scalar_subquery()
            .label("active_category_count"),
            select(func.count(Supplier.id))
            .where(Supplier.is_active.is_(True))
            .scalar_subquery()
            .label("active_supplier_count"),
            select(func.count(Product.id))
            .where(*low_stock)
            .scalar_subquery()
            .label("low_stock_product_count"),
            select(func.coalesce(func.sum(Product.quantity_on_hand), 0))
            .where(active_products)
            .scalar_subquery()
            .label("total_inventory_quantity"),
        )
    ).mappings().one()

    product_filters = list(low_stock)
    search_term = search.strip() if search is not None else ""
    if search_term:
        pattern = f"%{search_term}%"
        product_filters.append(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
            )
        )
        total = session.scalar(
            select(func.count(Product.id)).where(*product_filters)
        ) or 0
    else:
        total = summary_row["low_stock_product_count"]
    products = session.scalars(
        select(Product)
        .where(*product_filters)
        .options(joinedload(Product.category), joinedload(Product.supplier))
        .order_by(Product.name, Product.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return DashboardResponse(
        summary=DashboardSummary(**summary_row),
        low_stock_products=LowStockProductPage(
            items=[
                LowStockProduct(
                    product_id=product.id,
                    name=product.name,
                    sku=product.sku,
                    category_id=product.category_id,
                    category_name=product.category.name,
                    supplier_id=product.supplier_id,
                    supplier_name=(
                        product.supplier.name
                        if product.supplier is not None
                        else None
                    ),
                    quantity_on_hand=product.quantity_on_hand,
                    minimum_stock_level=product.minimum_stock_level,
                )
                for product in products
            ],
            page=page,
            page_size=page_size,
            total=total,
        ),
    )
