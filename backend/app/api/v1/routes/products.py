from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user, require_roles
from app.db.session import get_db
from app.models.user import UserRole
from app.schemas.products import (
    ProductCreate,
    ProductPage,
    ProductResponse,
    ProductUpdate,
)
from app.services.products import (
    create_product,
    deactivate_product,
    get_product,
    get_product_by_qr_token,
    list_products,
    update_product,
)


router = APIRouter(prefix="/products", tags=["products"])
_MANAGER_ROLES = (
    UserRole.ADMIN,
    UserRole.INVENTORY_MANAGER,
)


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a product",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def create_product_endpoint(
    request: ProductCreate,
    session: Session = Depends(get_db),
) -> ProductResponse:
    return create_product(session, request)


@router.get(
    "",
    response_model=ProductPage,
    summary="List and search active products",
    dependencies=[Depends(get_active_user)],
)
def list_products_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    category: str | None = Query(default=None, max_length=100),
    session: Session = Depends(get_db),
) -> ProductPage:
    products, total = list_products(
        session,
        page=page,
        page_size=page_size,
        search=search,
        category=category,
    )
    return ProductPage(
        items=products,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/qr/{qr_token}",
    response_model=ProductResponse,
    summary="Find an active product by its opaque QR token",
    dependencies=[Depends(get_active_user)],
)
def get_product_by_qr(
    qr_token: UUID,
    session: Session = Depends(get_db),
) -> ProductResponse:
    return get_product_by_qr_token(session, str(qr_token))


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    summary="Get an active product",
    dependencies=[Depends(get_active_user)],
)
def get_product_endpoint(
    product_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> ProductResponse:
    return get_product(session, product_id)


@router.patch(
    "/{product_id}",
    response_model=ProductResponse,
    summary="Update product details",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def update_product_endpoint(
    request: ProductUpdate,
    product_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> ProductResponse:
    return update_product(session, product_id, request)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Deactivate a product without deleting its history",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def delete_product_endpoint(
    product_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Response:
    deactivate_product(session, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
