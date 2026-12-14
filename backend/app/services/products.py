from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import api_exception
from app.models.product import Product
from app.schemas.products import ProductCreate, ProductUpdate
from starlette import status


def _product_not_found():
    return api_exception(
        status.HTTP_404_NOT_FOUND,
        "PRODUCT_NOT_FOUND",
        "The requested product was not found.",
    )


def _sku_conflict():
    return api_exception(
        status.HTTP_409_CONFLICT,
        "PRODUCT_SKU_IN_USE",
        "A product with that SKU already exists.",
    )


def _is_sku_unique_violation(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    constraint_name = getattr(diagnostic, "constraint_name", None)
    if constraint_name is not None:
        return constraint_name == "uq_products_sku_ci"
    return "uq_products_sku_ci" in str(error.orig)


def _ensure_unique_sku(
    session: Session,
    sku: str,
    *,
    exclude_product_id: int | None = None,
) -> None:
    query = select(Product.id).where(func.lower(Product.sku) == sku.lower())
    if exclude_product_id is not None:
        query = query.where(Product.id != exclude_product_id)
    if session.scalar(query.limit(1)) is not None:
        raise _sku_conflict()


def list_products(
    session: Session,
    *,
    page: int,
    page_size: int,
    search: str | None,
    category: str | None,
) -> tuple[list[Product], int]:
    filters = [Product.is_active.is_(True)]
    if search is not None and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
            )
        )
    if category is not None and category.strip():
        filters.append(Product.category == category.strip())

    total = session.scalar(
        select(func.count()).select_from(Product).where(*filters)
    ) or 0
    products = session.scalars(
        select(Product)
        .where(*filters)
        .order_by(Product.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return products, total


def get_product(session: Session, product_id: int) -> Product:
    product = session.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.is_active.is_(True),
        )
    )
    if product is None:
        raise _product_not_found()
    return product


def get_product_by_qr_token(session: Session, qr_token: str) -> Product:
    product = session.scalar(
        select(Product).where(
            Product.qr_token == qr_token,
            Product.is_active.is_(True),
        )
    )
    if product is None:
        raise _product_not_found()
    return product


def create_product(session: Session, request: ProductCreate) -> Product:
    _ensure_unique_sku(session, request.sku)
    product = Product(**request.model_dump())
    session.add(product)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if _is_sku_unique_violation(error):
            raise _sku_conflict() from error
        raise
    session.refresh(product)
    return product


def update_product(
    session: Session,
    product_id: int,
    request: ProductUpdate,
) -> Product:
    product = session.scalar(
        select(Product)
        .where(
            Product.id == product_id,
            Product.is_active.is_(True),
        )
        .with_for_update()
    )
    if product is None:
        raise _product_not_found()

    changes = request.model_dump(exclude_unset=True)
    if "sku" in changes:
        _ensure_unique_sku(
            session,
            changes["sku"],
            exclude_product_id=product.id,
        )
    for field, value in changes.items():
        setattr(product, field, value)

    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if _is_sku_unique_violation(error):
            raise _sku_conflict() from error
        raise
    session.refresh(product)
    return product


def deactivate_product(session: Session, product_id: int) -> None:
    product = session.scalar(
        select(Product)
        .where(
            Product.id == product_id,
            Product.is_active.is_(True),
        )
        .with_for_update()
    )
    if product is None:
        raise _product_not_found()

    product.is_active = False
    session.commit()
