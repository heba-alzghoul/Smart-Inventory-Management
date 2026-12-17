from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from starlette import status

from app.core.errors import api_exception
from app.models.product import Product
from app.models.sales_order import (
    SalesOrder,
    SalesOrderItem,
    SalesOrderStatus,
)
from app.models.user import User, UserRole
from app.schemas.inventory_movements import MovementOperation
from app.schemas.sales_orders import (
    SalesOrderCancel,
    SalesOrderCreate,
    SalesOrderItemCreate,
    SalesOrderStatus as SalesOrderStatusSchema,
    SalesOrderUpdate,
)
from app.services.inventory_movements import append_stock_movement


_MANAGER_ROLES = {UserRole.ADMIN, UserRole.INVENTORY_MANAGER}


def _order_not_found() -> HTTPException:
    return api_exception(
        status.HTTP_404_NOT_FOUND,
        "SALES_ORDER_NOT_FOUND",
        "The requested sales order was not found.",
    )


def _order_forbidden() -> HTTPException:
    return api_exception(
        status.HTTP_403_FORBIDDEN,
        "SALES_ORDER_FORBIDDEN",
        "You do not have permission to access this sales order.",
    )


def _order_conflict(code: str, message: str) -> HTTPException:
    return api_exception(status.HTTP_409_CONFLICT, code, message)


def _order_state_conflict(status_value: str) -> HTTPException:
    return _order_conflict(
        "INVALID_ORDER_STATE",
        f"This operation is not allowed for an order in {status_value} status.",
    )


def _can_manage_all(actor: User) -> bool:
    return actor.role in _MANAGER_ROLES


def _ensure_confirmation_permission(actor: User) -> None:
    if not _can_manage_all(actor):
        raise api_exception(
            status.HTTP_403_FORBIDDEN,
            "SALES_ORDER_CONFIRM_FORBIDDEN",
            "Only Admins and Inventory Managers can confirm sales orders.",
        )


def _ensure_order_access(order: SalesOrder, actor: User) -> None:
    if not _can_manage_all(actor) and order.created_by != actor.id:
        raise _order_forbidden()


def _load_order(
    session: Session,
    order_id: int,
    actor: User,
    *,
    for_update: bool = False,
) -> SalesOrder:
    query = (
        select(SalesOrder)
        .where(SalesOrder.id == order_id)
        .options(selectinload(SalesOrder.items))
    )
    if for_update:
        query = query.with_for_update().execution_options(populate_existing=True)
    order = session.scalar(query)
    if order is None:
        raise _order_not_found()
    _ensure_order_access(order, actor)
    return order


def _lock_active_products(
    session: Session,
    product_ids: set[int],
) -> dict[int, Product]:
    products = session.scalars(
        select(Product)
        .where(Product.id.in_(sorted(product_ids)))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    products_by_id = {product.id: product for product in products}
    if len(products_by_id) != len(product_ids):
        raise api_exception(
            status.HTTP_404_NOT_FOUND,
            "PRODUCT_NOT_FOUND",
            "One or more requested products were not found.",
        )
    if any(not product.is_active for product in products):
        raise _order_conflict(
            "PRODUCT_INACTIVE",
            "Sales orders can contain only active products.",
        )
    return products_by_id


def _build_items(
    requested_items: list[SalesOrderItemCreate],
    products: dict[int, Product],
) -> list[SalesOrderItem]:
    return [
        SalesOrderItem(
            product_id=line.product_id,
            product_name_snapshot=products[line.product_id].name,
            product_sku_snapshot=products[line.product_id].sku,
            quantity=line.quantity,
        )
        for line in requested_items
    ]


def create_sales_order(
    session: Session,
    request: SalesOrderCreate,
    actor: User,
) -> SalesOrder:
    try:
        products = _lock_active_products(
            session,
            {line.product_id for line in request.items},
        )
        order = SalesOrder(
            order_number=f"SO-{uuid4().hex.upper()}",
            created_by=actor.id,
            status=SalesOrderStatus.DRAFT.value,
            note=request.note,
        )
        order.items = _build_items(request.items, products)
        session.add(order)
        session.flush()
        session.commit()
        return order
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError as error:
        session.rollback()
        raise _order_conflict(
            "SALES_ORDER_CONFLICT",
            "The sales order conflicts with current database records.",
        ) from error
    except SQLAlchemyError:
        session.rollback()
        raise


def list_sales_orders(
    session: Session,
    actor: User,
    *,
    page: int,
    page_size: int,
    order_status: SalesOrderStatusSchema | None,
    from_time: datetime | None,
    to_time: datetime | None,
) -> tuple[list[SalesOrder], int]:
    if from_time is not None and to_time is not None and from_time > to_time:
        raise api_exception(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_DATE_RANGE",
            "The 'from' time must be earlier than or equal to the 'to' time.",
        )

    filters = []
    if not _can_manage_all(actor):
        filters.append(SalesOrder.created_by == actor.id)
    if order_status is not None:
        filters.append(SalesOrder.status == order_status.value)
    if from_time is not None:
        filters.append(SalesOrder.created_at >= from_time)
    if to_time is not None:
        filters.append(SalesOrder.created_at <= to_time)

    total = session.scalar(
        select(func.count()).select_from(SalesOrder).where(*filters)
    ) or 0
    orders = session.scalars(
        select(SalesOrder)
        .where(*filters)
        .options(selectinload(SalesOrder.items))
        .order_by(SalesOrder.created_at.desc(), SalesOrder.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return orders, total


def get_sales_order(
    session: Session,
    order_id: int,
    actor: User,
) -> SalesOrder:
    return _load_order(session, order_id, actor)


def get_sales_order_items(
    session: Session,
    order_id: int,
    actor: User,
) -> list[SalesOrderItem]:
    order = _load_order(session, order_id, actor)
    return order.items


def update_sales_order(
    session: Session,
    order_id: int,
    request: SalesOrderUpdate,
    actor: User,
) -> SalesOrder:
    try:
        order = _load_order(session, order_id, actor, for_update=True)
        if order.status != SalesOrderStatus.DRAFT.value:
            raise _order_state_conflict(order.status)

        changes = request.model_dump(exclude_unset=True)
        if "note" in changes:
            order.note = changes["note"]
        if "items" in changes:
            requested_items = changes["items"]
            products = _lock_active_products(
                session,
                {line["product_id"] for line in requested_items},
            )
            session.scalars(
                select(SalesOrderItem)
                .where(SalesOrderItem.order_id == order.id)
                .with_for_update()
            ).all()
            for existing_item in list(order.items):
                session.delete(existing_item)
            session.flush()
            order.items = [
                SalesOrderItem(
                    order_id=order.id,
                    product_id=line["product_id"],
                    product_name_snapshot=products[line["product_id"]].name,
                    product_sku_snapshot=products[line["product_id"]].sku,
                    quantity=line["quantity"],
                )
                for line in requested_items
            ]

        session.flush()
        session.commit()
        return order
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError as error:
        session.rollback()
        raise _order_conflict(
            "SALES_ORDER_CONFLICT",
            "The sales order conflicts with current database records.",
        ) from error
    except SQLAlchemyError:
        session.rollback()
        raise


def confirm_sales_order(
    session: Session,
    order_id: int,
    actor: User,
) -> SalesOrder:
    try:
        _ensure_confirmation_permission(actor)
        order = _load_order(session, order_id, actor, for_update=True)
        if order.status != SalesOrderStatus.DRAFT.value:
            raise _order_state_conflict(order.status)
        if not order.items:
            raise _order_conflict(
                "EMPTY_SALES_ORDER",
                "An empty sales order cannot be confirmed.",
            )

        product_ids = {item.product_id for item in order.items}
        products = _lock_active_products(session, product_ids)
        for item in order.items:
            if item.quantity > products[item.product_id].quantity_on_hand:
                raise _order_conflict(
                    "INSUFFICIENT_STOCK",
                    f"Insufficient stock for product {item.product_id}.",
                )

        for item in order.items:
            append_stock_movement(
                session,
                product=products[item.product_id],
                movement_type=MovementOperation.OUT,
                quantity=item.quantity,
                actor=actor,
                notes=f"Fulfilled internal sales order {order.order_number}",
                reference_type="INTERNAL_SALES_ORDER",
                reference_id=order.id,
                sales_order_id=order.id,
            )

        order.status = SalesOrderStatus.CONFIRMED.value
        order.confirmed_by = actor.id
        order.confirmed_at = datetime.now(UTC)
        session.flush()
        session.commit()
        return order
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError as error:
        session.rollback()
        raise _order_conflict(
            "SALES_ORDER_CONFLICT",
            "The sales order conflicts with current database records.",
        ) from error
    except SQLAlchemyError:
        session.rollback()
        raise


def cancel_sales_order(
    session: Session,
    order_id: int,
    request: SalesOrderCancel,
    actor: User,
) -> SalesOrder:
    try:
        order = _load_order(session, order_id, actor, for_update=True)
        if order.status != SalesOrderStatus.DRAFT.value:
            raise _order_state_conflict(order.status)
        order.status = SalesOrderStatus.CANCELLED.value
        order.cancelled_by = actor.id
        order.cancelled_at = datetime.now(UTC)
        order.cancellation_reason = request.reason
        session.commit()
        return order
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError as error:
        session.rollback()
        raise _order_conflict(
            "SALES_ORDER_CONFLICT",
            "The sales order conflicts with current database records.",
        ) from error
    except SQLAlchemyError:
        session.rollback()
        raise
