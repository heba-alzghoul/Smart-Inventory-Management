from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user, require_roles
from app.db.session import get_db
from app.models.category import Category
from app.models.user import UserRole
from app.schemas.categories import (
    CategoryCreate,
    CategoryPage,
    CategoryResponse,
    CategoryUpdate,
)
from app.services.categories import (
    create_category,
    deactivate_category,
    get_category,
    list_categories,
    update_category,
)


router = APIRouter(prefix="/categories", tags=["categories"])
_MANAGER_ROLES = (UserRole.ADMIN, UserRole.INVENTORY_MANAGER)


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a category",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def create_category_endpoint(
    request: CategoryCreate,
    session: Session = Depends(get_db),
) -> Category:
    return create_category(session, request)


@router.get(
    "",
    response_model=CategoryPage,
    summary="List categories",
    dependencies=[Depends(get_active_user)],
)
def list_categories_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    is_active: bool | None = Query(default=None),
    session: Session = Depends(get_db),
) -> CategoryPage:
    categories, total = list_categories(
        session,
        page=page,
        page_size=page_size,
        is_active=is_active,
    )
    return CategoryPage(
        items=categories,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/{category_id}",
    response_model=CategoryResponse,
    summary="Retrieve a category",
    dependencies=[Depends(get_active_user)],
)
def get_category_endpoint(
    category_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Category:
    return get_category(session, category_id)


@router.patch(
    "/{category_id}",
    response_model=CategoryResponse,
    summary="Update a category",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def update_category_endpoint(
    request: CategoryUpdate,
    category_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Category:
    return update_category(session, category_id, request)


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Deactivate a category without deleting history",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def deactivate_category_endpoint(
    category_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Response:
    deactivate_category(session, category_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
