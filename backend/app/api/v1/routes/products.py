from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import AwareDatetime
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
from app.schemas.inventory_movements import MovementPage, MovementType
from app.services.inventory_movements import list_product_movements
from app.services.products import (
    create_product,
    deactivate_product,
    generate_product_qr_png,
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
    category_id: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_db),
) -> ProductPage:
    products, total = list_products(
        session,
        page=page,
        page_size=page_size,
        search=search,
        category_id=category_id,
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
    "/{product_id}/qr",
    response_class=Response,
    summary="Get a product QR code as a PNG image",
    response_description="PNG image encoding the product's opaque QR token.",
    responses={
        200: {
            "content": {
                "image/png": {
                    "schema": {"type": "string", "format": "binary"},
                }
            }
        }
    },
    dependencies=[Depends(get_active_user)],
)
def get_product_qr(
    product_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Response:
    return Response(
        content=generate_product_qr_png(session, product_id),
        media_type="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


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


@router.get(
    "/{product_id}/movements",
    response_model=MovementPage,
    summary="List a product's inventory movement history",
    dependencies=[Depends(get_active_user)],
)
def list_product_movement_history(
    product_id: int = Path(ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    movement_type: MovementType | None = Query(default=None),
    employee_id: int | None = Query(default=None, ge=1),
    sales_order_id: int | None = Query(default=None, ge=1),
    from_time: AwareDatetime | None = Query(default=None, alias="from"),
    to_time: AwareDatetime | None = Query(default=None, alias="to"),
    session: Session = Depends(get_db),
) -> MovementPage:
    movements, total = list_product_movements(
        session,
        product_id,
        page=page,
        page_size=page_size,
        movement_type=movement_type,
        employee_id=employee_id,
        sales_order_id=sales_order_id,
        from_time=from_time,
        to_time=to_time,
    )
    return MovementPage(
        items=movements,
        page=page,
        page_size=page_size,
        total=total,
    )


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
