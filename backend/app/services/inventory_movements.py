from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import api_exception
from app.models.inventory_movement import InventoryMovement
from app.models.product import Product
from app.models.user import User
from app.schemas.inventory_movements import (
    AdjustmentDirection,
    CustomerReturnCreate,
    MovementCreate,
    MovementOperation,
    MovementType,
    StockAdjustmentCreate,
)
from starlette import status


_MAX_STOCK = 2_147_483_647


def _product_not_found() -> HTTPException:
    return api_exception(
        status.HTTP_404_NOT_FOUND,
        "PRODUCT_NOT_FOUND",
        "The requested product was not found.",
    )


def _product_inactive() -> HTTPException:
    return api_exception(
        status.HTTP_409_CONFLICT,
        "PRODUCT_INACTIVE",
        "Inventory movements cannot be recorded for an inactive product.",
    )


def _insufficient_stock() -> HTTPException:
    return api_exception(
        status.HTTP_409_CONFLICT,
        "INSUFFICIENT_STOCK",
        "The requested issue quantity exceeds available stock.",
    )


def _stock_limit_exceeded() -> HTTPException:
    return api_exception(
        status.HTTP_409_CONFLICT,
        "STOCK_LIMIT_EXCEEDED",
        "The resulting stock exceeds the supported integer range.",
    )


def _movement_conflict() -> HTTPException:
    return api_exception(
        status.HTTP_409_CONFLICT,
        "MOVEMENT_CONFLICT",
        "The movement conflicts with the current database state.",
    )


def _utc_naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None)


def append_stock_movement(
    session: Session,
    *,
    product: Product,
    movement_type: MovementOperation | MovementType | str,
    quantity: int,
    actor: User,
    notes: str | None = None,
    reference_type: str | None = None,
    reference_id: int | None = None,
    sales_order_id: int | None = None,
    adjustment_direction: AdjustmentDirection | None = None,
) -> InventoryMovement:
    if not product.is_active:
        raise _product_inactive()

    movement_value = (
        movement_type.value
        if isinstance(movement_type, (MovementOperation, MovementType))
        else movement_type
    )
    if movement_value == "ADJUSTMENT":
        if adjustment_direction is None or not notes or not notes.strip():
            raise api_exception(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "INVALID_ADJUSTMENT",
                "Adjustments require an increase/decrease direction and a reason.",
            )

    quantity_before = product.quantity_on_hand
    is_decrease = movement_value in {"OUT", "ADJUSTMENT_OUT"} or (
        movement_value == "ADJUSTMENT"
        and adjustment_direction == AdjustmentDirection.DECREASE
    )
    if is_decrease:
        if quantity > product.quantity_on_hand:
            raise _insufficient_stock()
        new_quantity = quantity_before - quantity
    else:
        new_quantity = quantity_before + quantity
        if new_quantity > _MAX_STOCK:
            raise _stock_limit_exceeded()
    product.quantity_on_hand = new_quantity

    movement = InventoryMovement(
        product_id=product.id,
        user_id=actor.id,
        sales_order_id=sales_order_id,
        movement_type=movement_value,
        quantity=quantity,
        quantity_before=quantity_before,
        quantity_after=new_quantity,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
        created_at=datetime.now(UTC).replace(tzinfo=None),
    )
    session.add(movement)
    return movement


def _record_product_movement(
    session: Session,
    *,
    product_id: int,
    movement_type: MovementOperation | MovementType,
    quantity: int,
    actor: User,
    notes: str | None,
    adjustment_direction: AdjustmentDirection | None = None,
) -> InventoryMovement:
    try:
        product = session.scalar(
            select(Product)
            .where(Product.id == product_id)
            .with_for_update()
        )
        if product is None:
            raise _product_not_found()
        movement = append_stock_movement(
            session,
            product=product,
            movement_type=movement_type,
            quantity=quantity,
            actor=actor,
            notes=notes,
            adjustment_direction=adjustment_direction,
        )
        session.flush()
        session.commit()
        return movement
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError as error:
        session.rollback()
        raise _movement_conflict() from error
    except SQLAlchemyError:
        session.rollback()
        raise


def record_movement(
    session: Session,
    request: MovementCreate,
    actor: User,
) -> InventoryMovement:
    return _record_product_movement(
        session,
        product_id=request.product_id,
        movement_type=request.movement_type,
        quantity=request.quantity,
        actor=actor,
        notes=request.notes,
    )


def record_stock_adjustment(
    session: Session,
    request: StockAdjustmentCreate,
    actor: User,
) -> InventoryMovement:
    return _record_product_movement(
        session,
        product_id=request.product_id,
        movement_type=MovementType.ADJUSTMENT,
        quantity=request.quantity,
        actor=actor,
        notes=request.reason,
        adjustment_direction=request.direction,
    )


def record_customer_return(
    session: Session,
    request: CustomerReturnCreate,
    actor: User,
) -> InventoryMovement:
    return _record_product_movement(
        session,
        product_id=request.product_id,
        movement_type=MovementType.RETURN,
        quantity=request.quantity,
        actor=actor,
        notes=request.reason,
    )


def list_movements(
    session: Session,
    *,
    page: int,
    page_size: int,
    product_id: int | None,
    movement_type: MovementType | None,
    employee_id: int | None,
    sales_order_id: int | None,
    from_time: datetime | None,
    to_time: datetime | None,
) -> tuple[list[InventoryMovement], int]:
    if from_time is not None and to_time is not None and from_time > to_time:
        raise api_exception(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_DATE_RANGE",
            "The 'from' time must be earlier than or equal to the 'to' time.",
        )

    filters = []
    if product_id is not None:
        filters.append(InventoryMovement.product_id == product_id)
    if movement_type is not None:
        filters.append(
            InventoryMovement.movement_type == movement_type.value
        )
    if employee_id is not None:
        filters.append(InventoryMovement.user_id == employee_id)
    if sales_order_id is not None:
        filters.append(InventoryMovement.sales_order_id == sales_order_id)
    if from_time is not None:
        filters.append(
            InventoryMovement.created_at >= _utc_naive(from_time)
        )
    if to_time is not None:
        filters.append(
            InventoryMovement.created_at <= _utc_naive(to_time)
        )

    total = session.scalar(
        select(func.count())
        .select_from(InventoryMovement)
        .where(*filters)
    ) or 0
    movements = session.scalars(
        select(InventoryMovement)
        .where(*filters)
        .order_by(
            InventoryMovement.created_at.desc(),
            InventoryMovement.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return movements, total


def list_product_movements(
    session: Session,
    product_id: int,
    *,
    page: int,
    page_size: int,
    movement_type: MovementType | None,
    employee_id: int | None,
    sales_order_id: int | None,
    from_time: datetime | None,
    to_time: datetime | None,
) -> tuple[list[InventoryMovement], int]:
    if session.get(Product, product_id) is None:
        raise _product_not_found()
    return list_movements(
        session,
        page=page,
        page_size=page_size,
        product_id=product_id,
        movement_type=movement_type,
        employee_id=employee_id,
        sales_order_id=sales_order_id,
        from_time=from_time,
        to_time=to_time,
    )


def get_movement(session: Session, movement_id: int) -> InventoryMovement:
    movement = session.get(InventoryMovement, movement_id)
    if movement is None:
        raise api_exception(
            status.HTTP_404_NOT_FOUND,
            "MOVEMENT_NOT_FOUND",
            "The requested inventory movement was not found.",
        )
    return movement
