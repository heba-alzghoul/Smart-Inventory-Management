from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user, require_roles
from app.db.session import get_db
from app.models.supplier import Supplier
from app.models.user import UserRole
from app.schemas.suppliers import (
    SupplierCreate,
    SupplierPage,
    SupplierResponse,
    SupplierUpdate,
)
from app.services.suppliers import (
    create_supplier,
    deactivate_supplier,
    get_supplier,
    list_suppliers,
    update_supplier,
)


router = APIRouter(prefix="/suppliers", tags=["suppliers"])
_MANAGER_ROLES = (UserRole.ADMIN, UserRole.INVENTORY_MANAGER)


@router.post(
    "",
    response_model=SupplierResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a supplier",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def create_supplier_endpoint(
    request: SupplierCreate,
    session: Session = Depends(get_db),
) -> Supplier:
    return create_supplier(session, request)


@router.get(
    "",
    response_model=SupplierPage,
    summary="List suppliers",
    dependencies=[Depends(get_active_user)],
)
def list_suppliers_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    is_active: bool | None = Query(default=None),
    session: Session = Depends(get_db),
) -> SupplierPage:
    suppliers, total = list_suppliers(
        session,
        page=page,
        page_size=page_size,
        is_active=is_active,
    )
    return SupplierPage(
        items=suppliers,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/{supplier_id}",
    response_model=SupplierResponse,
    summary="Retrieve a supplier",
    dependencies=[Depends(get_active_user)],
)
def get_supplier_endpoint(
    supplier_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Supplier:
    return get_supplier(session, supplier_id)


@router.patch(
    "/{supplier_id}",
    response_model=SupplierResponse,
    summary="Update a supplier",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def update_supplier_endpoint(
    request: SupplierUpdate,
    supplier_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Supplier:
    return update_supplier(session, supplier_id, request)


@router.delete(
    "/{supplier_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Deactivate a supplier without deleting history",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
def deactivate_supplier_endpoint(
    supplier_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> Response:
    deactivate_supplier(session, supplier_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
