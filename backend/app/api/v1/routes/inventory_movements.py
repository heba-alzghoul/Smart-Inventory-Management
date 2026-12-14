from fastapi import APIRouter, Depends, Path, Query, status
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.inventory_movements import (
    MovementCreate,
    MovementPage,
    MovementOperation,
    MovementResponse,
)
from app.services.inventory_movements import (
    get_movement,
    list_movements,
    record_movement,
)


router = APIRouter(
    prefix="/movements",
    tags=["inventory movements"],
    dependencies=[Depends(get_active_user)],
)


@router.post(
    "",
    response_model=MovementResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record an inventory movement",
)
def create_movement(
    request: MovementCreate,
    actor: User = Depends(get_active_user),
    session: Session = Depends(get_db),
) -> MovementResponse:
    return record_movement(session, request, actor)


@router.get(
    "",
    response_model=MovementPage,
    summary="List and filter inventory movements",
)
def list_movement_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    product_id: int | None = Query(default=None, ge=1),
    movement_type: MovementOperation | None = None,
    employee_id: int | None = Query(default=None, ge=1),
    from_time: AwareDatetime | None = Query(default=None, alias="from"),
    to_time: AwareDatetime | None = Query(default=None, alias="to"),
    session: Session = Depends(get_db),
) -> MovementPage:
    movements, total = list_movements(
        session,
        page=page,
        page_size=page_size,
        product_id=product_id,
        movement_type=movement_type,
        employee_id=employee_id,
        from_time=from_time,
        to_time=to_time,
    )
    return MovementPage(
        items=movements,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/{movement_id}",
    response_model=MovementResponse,
    summary="Get an inventory movement",
)
def get_movement_by_id(
    movement_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> MovementResponse:
    return get_movement(session, movement_id)
