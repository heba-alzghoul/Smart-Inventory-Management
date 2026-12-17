from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.security as security
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import (
    Category,
    InventoryMovement,
    Product,
    SalesOrder,
    User,
    UserRole,
)


TEST_PASSWORD = "A-valid-test-password-2026"
TEST_SIGNING_SECRET = "test-only-signing-key-with-at-least-32-characters"


@pytest.fixture
def api(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    settings = Settings(
        jwt_secret_key=SecretStr(TEST_SIGNING_SECRET),
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
    )
    monkeypatch.setattr(security, "get_settings", lambda: settings)

    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    with test_sessions.begin() as session:
        session.add(Category(name="General"))

    def override_get_db() -> Iterator[Session]:
        with test_sessions() as session:
            yield session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, test_sessions
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        engine.dispose()


def insert_user(
    sessions: sessionmaker[Session],
    *,
    username: str,
    role: UserRole = UserRole.EMPLOYEE,
) -> User:
    with sessions() as session:
        user = User(
            full_name=f"{username.title()} User",
            username=username.lower(),
            email=f"{username.lower()}@example.com",
            hashed_password=security.hash_password(TEST_PASSWORD),
            role=role,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user


def insert_product(
    sessions: sessionmaker[Session],
    *,
    sku: str,
    quantity_on_hand: int,
    is_active: bool = True,
) -> Product:
    with sessions() as session:
        product = Product(
            name=f"Product {sku}",
            sku=sku,
            category_id=1,
            legacy_category="General",
            cost_price=Decimal("2.00"),
            selling_price=Decimal("3.00"),
            quantity_on_hand=quantity_on_hand,
            is_active=is_active,
        )
        session.add(product)
        session.commit()
        session.refresh(product)
        return product


def authorization_header(user: User) -> dict[str, str]:
    token, _ = security.create_access_token(user.id, user.role)
    return {"Authorization": f"Bearer {token}"}


def create_order(
    client: TestClient,
    user: User,
    items: list[dict[str, int]],
    **extra: object,
):
    payload: dict[str, object] = {"items": items}
    payload.update(extra)
    return client.post(
        "/api/v1/sales-orders",
        json=payload,
        headers=authorization_header(user),
    )


def test_create_order_snapshots_items_without_changing_stock(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="creator")
    first = insert_product(sessions, sku="ORDER-1", quantity_on_hand=12)
    second = insert_product(sessions, sku="ORDER-2", quantity_on_hand=8)

    response = create_order(
        client,
        employee,
        [
            {"product_id": first.id, "quantity": 2},
            {"product_id": second.id, "quantity": 3},
        ],
        note="Internal request",
    )

    assert response.status_code == 201
    result = response.json()
    assert result["order_number"].startswith("SO-")
    assert result["employee_id"] == employee.id
    assert result["status"] == "DRAFT"
    assert result["total_quantity"] == 5
    assert {item["product_sku"] for item in result["items"]} == {
        first.sku,
        second.sku,
    }
    with sessions() as session:
        assert session.get(Product, first.id).quantity_on_hand == 12
        assert session.get(Product, second.id).quantity_on_hand == 8
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0

    item_response = client.get(
        f"/api/v1/sales-orders/{result['id']}/items",
        headers=authorization_header(employee),
    )
    assert item_response.status_code == 200
    assert len(item_response.json()) == 2


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{"product_id": 1, "quantity": 0}],
        [{"product_id": 1, "quantity": -1}],
        [{"product_id": 1, "quantity": 1.5}],
        [
            {"product_id": 1, "quantity": 1},
            {"product_id": 1, "quantity": 2},
        ],
    ],
)
def test_invalid_order_items_are_rejected(
    api: tuple[TestClient, sessionmaker[Session]],
    items: list[dict[str, int]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="invalid")

    response = create_order(client, employee, items)

    assert response.status_code == 422


def test_nonexistent_and_inactive_products_are_rejected(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="product-check")
    inactive = insert_product(
        sessions,
        sku="ORDER-INACTIVE",
        quantity_on_hand=1,
        is_active=False,
    )

    inactive_response = create_order(
        client,
        employee,
        [{"product_id": inactive.id, "quantity": 1}],
    )
    missing_response = create_order(
        client,
        employee,
        [{"product_id": 999999, "quantity": 1}],
    )

    assert inactive_response.status_code == 409
    assert inactive_response.json()["error"]["code"] == "PRODUCT_INACTIVE"
    assert missing_response.status_code == 404


def test_employee_can_edit_own_draft_items_and_note(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="draft-editor")
    first = insert_product(sessions, sku="EDIT-1", quantity_on_hand=6)
    second = insert_product(sessions, sku="EDIT-2", quantity_on_hand=9)
    order_id = create_order(
        client,
        employee,
        [{"product_id": first.id, "quantity": 1}],
    ).json()["id"]

    response = client.patch(
        f"/api/v1/sales-orders/{order_id}",
        json={
            "items": [
                {"product_id": first.id, "quantity": 2},
                {"product_id": second.id, "quantity": 3},
            ],
            "note": "Revised request",
        },
        headers=authorization_header(employee),
    )

    assert response.status_code == 200
    assert response.json()["note"] == "Revised request"
    assert response.json()["total_quantity"] == 5
    assert {item["product_id"] for item in response.json()["items"]} == {
        first.id,
        second.id,
    }
    with sessions() as session:
        assert session.get(Product, first.id).quantity_on_hand == 6
        assert session.get(Product, second.id).quantity_on_hand == 9


def test_confirmation_deducts_stock_and_creates_linked_out_movements(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="confirmation-owner")
    confirmer = insert_user(
        sessions,
        username="confirmer",
        role=UserRole.INVENTORY_MANAGER,
    )
    first = insert_product(sessions, sku="CONFIRM-1", quantity_on_hand=10)
    second = insert_product(sessions, sku="CONFIRM-2", quantity_on_hand=7)
    order_id = create_order(
        client,
        employee,
        [
            {"product_id": first.id, "quantity": 4},
            {"product_id": second.id, "quantity": 2},
        ],
    ).json()["id"]

    response = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        headers=authorization_header(confirmer),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "CONFIRMED"
    assert response.json()["confirmed_by"] == confirmer.id
    assert response.json()["confirmed_at"] is not None
    order_movements = client.get(
        "/api/v1/movements",
        params={"sales_order_id": order_id},
        headers=authorization_header(confirmer),
    )
    assert order_movements.status_code == 200
    assert order_movements.json()["total"] == 2
    with sessions() as session:
        assert session.get(Product, first.id).quantity_on_hand == 6
        assert session.get(Product, second.id).quantity_on_hand == 5
        movements = session.scalars(
            select(InventoryMovement)
            .where(InventoryMovement.reference_id == order_id)
            .order_by(InventoryMovement.product_id)
        ).all()
        assert len(movements) == 2
        assert all(movement.movement_type == "OUT" for movement in movements)
        assert all(movement.user_id == confirmer.id for movement in movements)
        assert all(movement.sales_order_id == order_id for movement in movements)
        assert {
            (movement.quantity_before, movement.quantity_after)
            for movement in movements
        } == {(10, 6), (7, 5)}
        assert all(
            movement.reference_type == "INTERNAL_SALES_ORDER"
            for movement in movements
        )
        assert {movement.quantity for movement in movements} == {2, 4}


def test_insufficient_stock_rolls_back_all_order_effects(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="short-stock")
    manager = insert_user(
        sessions,
        username="short-stock-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    first = insert_product(sessions, sku="SHORT-1", quantity_on_hand=5)
    second = insert_product(sessions, sku="SHORT-2", quantity_on_hand=1)
    order_id = create_order(
        client,
        employee,
        [
            {"product_id": first.id, "quantity": 2},
            {"product_id": second.id, "quantity": 2},
        ],
    ).json()["id"]

    response = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        headers=authorization_header(manager),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    with sessions() as session:
        assert session.get(Product, first.id).quantity_on_hand == 5
        assert session.get(Product, second.id).quantity_on_hand == 1
        assert session.get(SalesOrder, order_id).status == "DRAFT"
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_movement_insert_failure_rolls_back_confirmation(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="flush-failure")
    manager = insert_user(
        sessions,
        username="flush-failure-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="FLUSH-FAIL", quantity_on_hand=5)
    order_id = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 3}],
    ).json()["id"]

    def fail_movement_flush(
        session: Session,
        _flush_context: object,
        _instances: object,
    ) -> None:
        if any(isinstance(value, InventoryMovement) for value in session.new):
            raise IntegrityError(
                "simulated movement insert failure",
                {},
                RuntimeError("simulated"),
            )

    event.listen(Session, "before_flush", fail_movement_flush)
    try:
        response = client.post(
            f"/api/v1/sales-orders/{order_id}/confirm",
            headers=authorization_header(manager),
        )
    finally:
        event.remove(Session, "before_flush", fail_movement_flush)

    assert response.status_code == 409
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 5
        assert session.get(SalesOrder, order_id).status == "DRAFT"
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_repeated_confirmation_and_invalid_transitions_are_blocked(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="transitions-owner")
    manager = insert_user(
        sessions,
        username="transitions-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="TRANSITIONS", quantity_on_hand=5)
    order_id = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 2}],
    ).json()["id"]
    headers = authorization_header(manager)

    confirmed = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        headers=headers,
    )
    repeated = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        headers=headers,
    )
    edit_confirmed = client.patch(
        f"/api/v1/sales-orders/{order_id}",
        json={"note": "too late"},
        headers=headers,
    )
    cancel_confirmed = client.post(
        f"/api/v1/sales-orders/{order_id}/cancel",
        headers=headers,
    )

    assert confirmed.status_code == 200
    assert repeated.status_code == 409
    assert edit_confirmed.status_code == 409
    assert cancel_confirmed.status_code == 409
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 3
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 1
        assert session.scalar(
            select(func.count())
            .select_from(InventoryMovement)
            .where(InventoryMovement.sales_order_id == order_id)
        ) == 1


def test_cancel_draft_does_not_change_stock_and_cannot_be_confirmed(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="cancel-draft")
    product = insert_product(sessions, sku="CANCEL-DRAFT", quantity_on_hand=5)
    order_id = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 2}],
    ).json()["id"]
    headers = authorization_header(employee)

    cancelled = client.post(
        f"/api/v1/sales-orders/{order_id}/cancel",
        json={"reason": "Request withdrawn"},
        headers=headers,
    )
    confirmation = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        headers=headers,
    )
    edit_cancelled = client.patch(
        f"/api/v1/sales-orders/{order_id}",
        json={"note": "cannot edit cancelled order"},
        headers=headers,
    )

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["cancellation_reason"] == "Request withdrawn"
    assert confirmation.status_code == 403
    assert edit_cancelled.status_code == 409
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 5
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_employee_cannot_confirm_own_or_another_employees_order(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    owner = insert_user(sessions, username="confirm-owner")
    other_owner = insert_user(sessions, username="confirm-other-owner")
    product = insert_product(sessions, sku="EMPLOYEE-CONFIRM", quantity_on_hand=5)
    own_order_id = create_order(
        client,
        owner,
        [{"product_id": product.id, "quantity": 1}],
    ).json()["id"]
    other_order_id = create_order(
        client,
        other_owner,
        [{"product_id": product.id, "quantity": 1}],
    ).json()["id"]

    own_confirmation = client.post(
        f"/api/v1/sales-orders/{own_order_id}/confirm",
        headers=authorization_header(owner),
    )
    other_confirmation = client.post(
        f"/api/v1/sales-orders/{other_order_id}/confirm",
        headers=authorization_header(owner),
    )

    assert own_confirmation.status_code == 403
    assert other_confirmation.status_code == 403
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 5
        assert session.get(SalesOrder, own_order_id).status == "DRAFT"
        assert session.get(SalesOrder, other_order_id).status == "DRAFT"
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


@pytest.mark.parametrize(
    "role",
    [UserRole.INVENTORY_MANAGER, UserRole.ADMIN],
)
def test_managers_and_admins_can_confirm_employee_orders(
    api: tuple[TestClient, sessionmaker[Session]],
    role: UserRole,
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username=f"confirm-owner-{role.value}")
    confirmer = insert_user(
        sessions,
        username=f"confirmer-{role.value}",
        role=role,
    )
    product = insert_product(
        sessions,
        sku=f"CONFIRM-ROLE-{role.value}",
        quantity_on_hand=4,
    )
    order_id = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 2}],
    ).json()["id"]

    response = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        headers=authorization_header(confirmer),
    )

    assert response.status_code == 200
    assert response.json()["confirmed_by"] == confirmer.id
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 2
        assert session.get(SalesOrder, order_id).status == "CONFIRMED"


def test_employee_cannot_cancel_another_employees_draft(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    owner = insert_user(sessions, username="cancel-owner")
    other_employee = insert_user(sessions, username="cancel-other")
    product = insert_product(sessions, sku="EMPLOYEE-CANCEL", quantity_on_hand=4)
    order_id = create_order(
        client,
        owner,
        [{"product_id": product.id, "quantity": 1}],
    ).json()["id"]

    response = client.post(
        f"/api/v1/sales-orders/{order_id}/cancel",
        headers=authorization_header(other_employee),
    )

    assert response.status_code == 403
    with sessions() as session:
        assert session.get(SalesOrder, order_id).status == "DRAFT"
        assert session.get(Product, product.id).quantity_on_hand == 4


@pytest.mark.parametrize(
    "role",
    [UserRole.INVENTORY_MANAGER, UserRole.ADMIN],
)
def test_managers_and_admins_can_cancel_any_draft(
    api: tuple[TestClient, sessionmaker[Session]],
    role: UserRole,
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username=f"cancel-owner-{role.value}")
    manager = insert_user(
        sessions,
        username=f"canceller-{role.value}",
        role=role,
    )
    product = insert_product(
        sessions,
        sku=f"CANCEL-ROLE-{role.value}",
        quantity_on_hand=4,
    )
    order_id = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 2}],
    ).json()["id"]

    response = client.post(
        f"/api/v1/sales-orders/{order_id}/cancel",
        json={"reason": "Not needed"},
        headers=authorization_header(manager),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    assert response.json()["cancelled_by"] == manager.id
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 4
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_clients_cannot_forge_order_actor_or_confirmation_identity(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="actor-owner")
    manager = insert_user(
        sessions,
        username="actor-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="ACTOR-FIELDS", quantity_on_hand=3)

    forged_create = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 1}],
        created_by=manager.id,
        employee_id=manager.id,
        actor_id=manager.id,
    )
    assert forged_create.status_code == 422

    order_id = create_order(
        client,
        employee,
        [{"product_id": product.id, "quantity": 1}],
    ).json()["id"]
    forged_confirmation = client.post(
        f"/api/v1/sales-orders/{order_id}/confirm",
        json={
            "confirmed_by": employee.id,
            "actor_id": employee.id,
            "employee_id": employee.id,
        },
        headers=authorization_header(manager),
    )

    assert forged_confirmation.status_code == 200
    assert forged_confirmation.json()["employee_id"] == employee.id
    assert forged_confirmation.json()["confirmed_by"] == manager.id


def test_employees_are_limited_to_own_orders_but_managers_can_access_all(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    owner = insert_user(sessions, username="order-owner")
    other_employee = insert_user(sessions, username="other-employee")
    manager = insert_user(
        sessions,
        username="order-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="AUTHZ-ORDER", quantity_on_hand=5)
    order_id = create_order(
        client,
        owner,
        [{"product_id": product.id, "quantity": 1}],
    ).json()["id"]

    hidden = client.get(
        f"/api/v1/sales-orders/{order_id}",
        headers=authorization_header(other_employee),
    )
    forbidden_edit = client.patch(
        f"/api/v1/sales-orders/{order_id}",
        json={"note": "unauthorized"},
        headers=authorization_header(other_employee),
    )
    manager_read = client.get(
        f"/api/v1/sales-orders/{order_id}",
        headers=authorization_header(manager),
    )
    manager_edit = client.patch(
        f"/api/v1/sales-orders/{order_id}",
        json={"note": "Manager update"},
        headers=authorization_header(manager),
    )
    anonymous = client.get("/api/v1/sales-orders")

    assert hidden.status_code == 403
    assert forbidden_edit.status_code == 403
    assert manager_read.status_code == 200
    assert manager_edit.status_code == 200
    assert anonymous.status_code == 401


def test_order_list_filters_status_dates_and_employee_visibility(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    owner = insert_user(sessions, username="history-owner")
    other = insert_user(sessions, username="history-other")
    manager = insert_user(
        sessions,
        username="history-manager",
        role=UserRole.ADMIN,
    )
    product = insert_product(sessions, sku="HISTORY-ORDER", quantity_on_hand=5)
    owner_draft = create_order(
        client,
        owner,
        [{"product_id": product.id, "quantity": 1}],
    ).json()
    owner_confirmed = create_order(
        client,
        owner,
        [{"product_id": product.id, "quantity": 1}],
    ).json()
    other_order = create_order(
        client,
        other,
        [{"product_id": product.id, "quantity": 1}],
    ).json()
    client.post(
        f"/api/v1/sales-orders/{owner_confirmed['id']}/confirm",
        headers=authorization_header(manager),
    )
    from_time = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    to_time = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    owner_list = client.get(
        "/api/v1/sales-orders",
        headers=authorization_header(owner),
    )
    confirmed_filter = client.get(
        "/api/v1/sales-orders",
        params={"status": "CONFIRMED", "from": from_time, "to": to_time},
        headers=authorization_header(manager),
    )
    paged = client.get(
        "/api/v1/sales-orders",
        params={"page": 1, "page_size": 1},
        headers=authorization_header(manager),
    )

    assert owner_list.status_code == 200
    assert owner_list.json()["total"] == 2
    assert {order["id"] for order in owner_list.json()["items"]} == {
        owner_draft["id"],
        owner_confirmed["id"],
    }
    assert confirmed_filter.json()["total"] == 1
    assert confirmed_filter.json()["items"][0]["id"] == owner_confirmed["id"]
    assert paged.json()["total"] == 3
    assert len(paged.json()["items"]) == 1
    assert other_order["id"] not in {
        order["id"] for order in owner_list.json()["items"]
    }
