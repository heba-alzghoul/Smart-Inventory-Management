from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import api_exception
from app.models.supplier import Supplier
from app.schemas.suppliers import SupplierCreate, SupplierUpdate


def _supplier_not_found():
    return api_exception(
        status.HTTP_404_NOT_FOUND,
        "SUPPLIER_NOT_FOUND",
        "The requested supplier was not found.",
    )


def list_suppliers(
    session: Session,
    *,
    page: int,
    page_size: int,
    is_active: bool | None,
) -> tuple[list[Supplier], int]:
    filters = []
    if is_active is not None:
        filters.append(Supplier.is_active.is_(is_active))

    total = session.scalar(
        select(func.count()).select_from(Supplier).where(*filters)
    ) or 0
    suppliers = session.scalars(
        select(Supplier)
        .where(*filters)
        .order_by(Supplier.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return suppliers, total


def get_supplier(session: Session, supplier_id: int) -> Supplier:
    supplier = session.get(Supplier, supplier_id)
    if supplier is None:
        raise _supplier_not_found()
    return supplier


def create_supplier(session: Session, request: SupplierCreate) -> Supplier:
    supplier = Supplier(
        name=request.name,
        contact_person=request.contact_person,
        email=str(request.email) if request.email is not None else None,
        phone=request.phone,
        address=request.address,
        is_active=True,
    )
    session.add(supplier)
    session.commit()
    session.refresh(supplier)
    return supplier


def update_supplier(
    session: Session,
    supplier_id: int,
    request: SupplierUpdate,
) -> Supplier:
    supplier = session.scalar(
        select(Supplier)
        .where(Supplier.id == supplier_id)
        .with_for_update()
    )
    if supplier is None:
        raise _supplier_not_found()

    changes = request.model_dump(exclude_unset=True)
    if "email" in changes and changes["email"] is not None:
        changes["email"] = str(changes["email"])
    for field, value in changes.items():
        setattr(supplier, field, value)

    session.commit()
    session.refresh(supplier)
    return supplier


def deactivate_supplier(session: Session, supplier_id: int) -> None:
    supplier = session.scalar(
        select(Supplier)
        .where(Supplier.id == supplier_id, Supplier.is_active.is_(True))
        .with_for_update()
    )
    if supplier is None:
        raise _supplier_not_found()

    supplier.is_active = False
    session.commit()
