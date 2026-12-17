from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette import status

from app.core.errors import api_exception
from app.models.category import Category
from app.models.product import Product
from app.schemas.categories import CategoryCreate, CategoryUpdate


def _category_not_found():
    return api_exception(
        status.HTTP_404_NOT_FOUND,
        "CATEGORY_NOT_FOUND",
        "The requested category was not found.",
    )


def _category_name_conflict():
    return api_exception(
        status.HTTP_409_CONFLICT,
        "CATEGORY_NAME_IN_USE",
        "A category with that name already exists.",
    )


def _category_in_use():
    return api_exception(
        status.HTTP_409_CONFLICT,
        "CATEGORY_IN_USE",
        "A category assigned to active products cannot be deactivated.",
    )


def _is_category_name_violation(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    constraint_name = getattr(diagnostic, "constraint_name", None)
    if constraint_name is not None:
        return constraint_name == "categories_name_key"
    message = str(error.orig)
    return (
        "categories_name_key" in message
        or "UNIQUE constraint failed: categories.name" in message
    )


def _ensure_unique_name(
    session: Session,
    name: str,
    *,
    exclude_category_id: int | None = None,
) -> None:
    query = select(Category.id).where(Category.name == name)
    if exclude_category_id is not None:
        query = query.where(Category.id != exclude_category_id)
    if session.scalar(query.limit(1)) is not None:
        raise _category_name_conflict()


def list_categories(
    session: Session,
    *,
    page: int,
    page_size: int,
    is_active: bool | None,
) -> tuple[list[Category], int]:
    filters = []
    if is_active is not None:
        filters.append(Category.is_active.is_(is_active))

    total = session.scalar(
        select(func.count()).select_from(Category).where(*filters)
    ) or 0
    categories = session.scalars(
        select(Category)
        .where(*filters)
        .order_by(Category.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return categories, total


def get_category(session: Session, category_id: int) -> Category:
    category = session.get(Category, category_id)
    if category is None:
        raise _category_not_found()
    return category


def create_category(session: Session, request: CategoryCreate) -> Category:
    _ensure_unique_name(session, request.name)
    category = Category(
        name=request.name,
        description=request.description,
    )
    session.add(category)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if _is_category_name_violation(error):
            raise _category_name_conflict() from error
        raise
    session.refresh(category)
    return category


def update_category(
    session: Session,
    category_id: int,
    request: CategoryUpdate,
) -> Category:
    category = session.scalar(
        select(Category)
        .where(Category.id == category_id)
        .with_for_update()
    )
    if category is None:
        raise _category_not_found()

    changes = request.model_dump(exclude_unset=True)
    old_name = category.name
    new_name = changes.get("name", category.name)
    if "name" in changes:
        _ensure_unique_name(
            session,
            new_name,
            exclude_category_id=category.id,
        )

    if changes.get("is_active") is False and category.is_active:
        product_id = session.scalar(
            select(Product.id)
            .where(
                Product.category_id == category.id,
                Product.is_active.is_(True),
            )
            .limit(1)
        )
        if product_id is not None:
            raise _category_in_use()

    for field, value in changes.items():
        setattr(category, field, value)
    if "name" in changes and new_name != old_name:
        session.execute(
            update(Product)
            .where(Product.category_id == category.id)
            .values(legacy_category=new_name)
        )

    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if _is_category_name_violation(error):
            raise _category_name_conflict() from error
        raise
    session.refresh(category)
    return category


def deactivate_category(session: Session, category_id: int) -> None:
    category = session.scalar(
        select(Category)
        .where(
            Category.id == category_id,
            Category.is_active.is_(True),
        )
        .with_for_update()
    )
    if category is None:
        raise _category_not_found()

    product_id = session.scalar(
        select(Product.id)
        .where(
            Product.category_id == category.id,
            Product.is_active.is_(True),
        )
        .limit(1)
    )
    if product_id is not None:
        raise _category_in_use()

    category.is_active = False
    session.commit()
