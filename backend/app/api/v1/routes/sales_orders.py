from fastapi import APIRouter, Body, Depends, Path, Query, status
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user, require_roles
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.sales_orders import (
    SalesOrderCancel,
    SalesOrderCreate,
    SalesOrderItemResponse,
    SalesOrderPage,
    SalesOrderResponse,
    SalesOrderStatus,
    SalesOrderUpdate,
)
from app.services.sales_orders import (
    cancel_sales_order,
    confirm_sales_order,
    create_sales_order,
    get_sales_order,
    get_sales_order_items,
    list_sales_orders,
    update_sales_order,
)


router = APIRouter(
    prefix="/sales-orders",
    tags=["internal sales orders"],
    dependencies=[Depends(get_active_user)],
)
_ORDER_MANAGER_ROLES = (UserRole.ADMIN, UserRole.INVENTORY_MANAGER)


@router.post(
    "",
    response_model=SalesOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an internal draft sales order",
)
def create_sales_order_endpoint(
    request: SalesOrderCreate,
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> SalesOrderResponse:
    return create_sales_order(session, request, actor)


@router.get(
    "",
    response_model=SalesOrderPage,
    summary="List internal sales orders",
)
def list_sales_orders_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    order_status: SalesOrderStatus | None = Query(default=None, alias="status"),
    from_time: AwareDatetime | None = Query(default=None, alias="from"),
    to_time: AwareDatetime | None = Query(default=None, alias="to"),
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> SalesOrderPage:
    orders, total = list_sales_orders(
        session,
        actor,
        page=page,
        page_size=page_size,
        order_status=order_status,
        from_time=from_time,
        to_time=to_time,
    )
    return SalesOrderPage(
        items=orders,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/{order_id}/items",
    response_model=list[SalesOrderItemResponse],
    summary="List an internal sales order's items",
)
def list_sales_order_items_endpoint(
    order_id: int = Path(ge=1),
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> list[SalesOrderItemResponse]:
    return get_sales_order_items(session, order_id, actor)


@router.get(
    "/{order_id}",
    response_model=SalesOrderResponse,
    summary="Get an internal sales order",
)
def get_sales_order_endpoint(
    order_id: int = Path(ge=1),
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> SalesOrderResponse:
    return get_sales_order(session, order_id, actor)


@router.patch(
    "/{order_id}",
    response_model=SalesOrderResponse,
    summary="Edit a draft internal sales order",
)
def update_sales_order_endpoint(
    request: SalesOrderUpdate,
    order_id: int = Path(ge=1),
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> SalesOrderResponse:
    return update_sales_order(session, order_id, request, actor)


@router.post(
    "/{order_id}/confirm",
    response_model=SalesOrderResponse,
    summary="Confirm and fulfill a draft internal sales order",
    dependencies=[Depends(require_roles(*_ORDER_MANAGER_ROLES))],
)
def confirm_sales_order_endpoint(
    order_id: int = Path(ge=1),
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> SalesOrderResponse:
    return confirm_sales_order(session, order_id, actor)


@router.post(
    "/{order_id}/cancel",
    response_model=SalesOrderResponse,
    summary="Cancel a draft internal sales order",
)
def cancel_sales_order_endpoint(
    request: SalesOrderCancel | None = Body(default=None),
    order_id: int = Path(ge=1),
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> SalesOrderResponse:
    return cancel_sales_order(
        session,
        order_id,
        request or SalesOrderCancel(),
        actor,
    )
