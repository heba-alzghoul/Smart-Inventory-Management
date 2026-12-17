from io import BytesIO

import qrcode
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.errors import api_exception
from app.models.category import Category
from app.models.product import Product
from app.models.supplier import Supplier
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


def _invalid_category_reference():
    return api_exception(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "INVALID_CATEGORY_REFERENCE",
        "The selected category does not exist or is inactive.",
    )


def _invalid_supplier_reference():
    return api_exception(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "INVALID_SUPPLIER_REFERENCE",
        "The selected supplier does not exist or is inactive.",
    )


def _get_active_category(session: Session, category_id: int) -> Category:
    category = session.scalar(
        select(Category)
        .where(
            Category.id == category_id,
            Category.is_active.is_(True),
        )
        .with_for_update()
    )
    if category is None:
        raise _invalid_category_reference()
    return category


def _get_active_supplier(
    session: Session,
    supplier_id: int | None,
) -> Supplier | None:
    if supplier_id is None:
        return None
    supplier = session.scalar(
        select(Supplier)
        .where(
            Supplier.id == supplier_id,
            Supplier.is_active.is_(True),
        )
        .with_for_update()
    )
    if supplier is None:
        raise _invalid_supplier_reference()
    return supplier


def _is_sku_unique_violation(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    constraint_name = getattr(diagnostic, "constraint_name", None)
    if constraint_name is not None:
        return constraint_name == "uq_products_sku_ci"
    return "uq_products_sku_ci" in str(error.orig)


def _ensure_unique_sku(
    session: Session,
    sku: str,
) -> None:
    query = select(Product.id).where(func.lower(Product.sku) == sku.lower())
    if session.scalar(query.limit(1)) is not None:
        raise _sku_conflict()


def list_products(
    session: Session,
    *,
    page: int,
    page_size: int,
    search: str | None,
    category_id: int | None,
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
    if category_id is not None:
        filters.append(Product.category_id == category_id)

    total = session.scalar(
        select(func.count()).select_from(Product).where(*filters)
    ) or 0
    products = session.scalars(
        select(Product)
        .where(*filters)
        .options(joinedload(Product.category), joinedload(Product.supplier))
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
        ).options(joinedload(Product.category), joinedload(Product.supplier))
    )
    if product is None:
        raise _product_not_found()
    return product


def get_product_by_qr_token(session: Session, qr_token: str) -> Product:
    product = session.scalar(
        select(Product).where(
            Product.qr_token == qr_token,
            Product.is_active.is_(True),
        ).options(joinedload(Product.category), joinedload(Product.supplier))
    )
    if product is None:
        raise _product_not_found()
    return product


def generate_product_qr_png(session: Session, product_id: int) -> bytes:
    product = get_product(session, product_id)
    image = qrcode.make(product.qr_token)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def create_product(session: Session, request: ProductCreate) -> Product:
    _ensure_unique_sku(session, request.sku)
    category = _get_active_category(session, request.category_id)
    supplier = _get_active_supplier(session, request.supplier_id)
    product = Product(
        **request.model_dump(),
        legacy_category=category.name,
        category=category,
        supplier=supplier,
    )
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
    for field, value in changes.items():
        if field == "category_id":
            category = _get_active_category(session, value)
            product.category = category
            product.legacy_category = category.name
        elif field == "supplier_id":
            product.supplier = _get_active_supplier(session, value)
        else:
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
