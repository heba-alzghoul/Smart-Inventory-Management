from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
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
from app.models import Category, InventoryMovement, Product, User, UserRole
from app.schemas.inventory_movements import (
    AdjustmentDirection,
    MovementCreate,
    MovementOperation,
    StockAdjustmentCreate,
)
from app.services.inventory_movements import (
    record_movement,
    record_stock_adjustment,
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


def post_movement(
    client: TestClient,
    user: User,
    *,
    product_id: int,
    movement_type: str,
    quantity: int,
    **extra: object,
):
    payload: dict[str, object] = {
        "product_id": product_id,
        "movement_type": movement_type,
        "quantity": quantity,
    }
    payload.update(extra)
    return client.post(
        "/api/v1/movements",
        json=payload,
        headers=authorization_header(user),
    )


def test_in_movement_increases_stock_and_records_employee(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="receiver")
    product = insert_product(sessions, sku="IN-1", quantity_on_hand=4)

    response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="IN",
        quantity=6,
        notes="Delivery received",
    )

    assert response.status_code == 201
    movement = response.json()
    assert movement["product_id"] == product.id
    assert movement["movement_type"] == "IN"
    assert movement["quantity"] == 6
    assert movement["employee_id"] == employee.id
    assert movement["notes"] == "Delivery received"
    timestamp = datetime.fromisoformat(
        movement["created_at"].replace("Z", "+00:00")
    )
    assert timestamp.utcoffset() == timedelta(0)
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 10
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 1


def test_out_movement_decreases_stock(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="issuer")
    product = insert_product(sessions, sku="OUT-1", quantity_on_hand=8)

    response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="OUT",
        quantity=3,
    )

    assert response.status_code == 201
    assert response.json()["movement_type"] == "OUT"
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 5


def test_adjustment_increase_and_decrease_require_reason_and_capture_snapshots(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="adjustment-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="ADJUST-1", quantity_on_hand=8)
    headers = authorization_header(manager)

    increase = client.post(
        "/api/v1/movements/adjustments",
        json={
            "product_id": product.id,
            "direction": "INCREASE",
            "quantity": 4,
            "reason": "Physical count found extra units",
        },
        headers=headers,
    )
    decrease = client.post(
        "/api/v1/movements/adjustments",
        json={
            "product_id": product.id,
            "direction": "DECREASE",
            "quantity": 3,
            "reason": "Damaged stock write-off",
        },
        headers=headers,
    )

    assert increase.status_code == 201
    assert increase.json()["movement_type"] == "ADJUSTMENT"
    assert increase.json()["quantity_before"] == 8
    assert increase.json()["quantity_after"] == 12
    assert increase.json()["quantity_delta"] == 4
    assert increase.json()["reason"] == "Physical count found extra units"
    assert increase.json()["employee_id"] == manager.id
    assert decrease.status_code == 201
    assert decrease.json()["quantity_before"] == 12
    assert decrease.json()["quantity_after"] == 9
    assert decrease.json()["quantity_delta"] == -3
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 9
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 2


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_adjustment_requires_a_nonblank_reason(
    api: tuple[TestClient, sessionmaker[Session]],
    reason: str | None,
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username=f"missing-reason-{str(reason)!r}",
        role=UserRole.ADMIN,
    )
    product = insert_product(sessions, sku="ADJUST-REASON", quantity_on_hand=4)
    payload: dict[str, object] = {
        "product_id": product.id,
        "direction": "INCREASE",
        "quantity": 1,
    }
    if reason is not None:
        payload["reason"] = reason

    response = client.post(
        "/api/v1/movements/adjustments",
        json=payload,
        headers=authorization_header(manager),
    )

    assert response.status_code == 422
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 4
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_employees_cannot_adjust_stock_and_decreases_cannot_make_stock_negative(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="adjustment-employee")
    manager = insert_user(
        sessions,
        username="adjustment-authorized",
        role=UserRole.ADMIN,
    )
    product = insert_product(sessions, sku="ADJUST-LOW", quantity_on_hand=2)
    payload = {
        "product_id": product.id,
        "direction": "DECREASE",
        "quantity": 3,
        "reason": "Count discrepancy",
    }

    unauthorized = client.post(
        "/api/v1/movements/adjustments",
        json=payload,
        headers=authorization_header(employee),
    )
    insufficient = client.post(
        "/api/v1/movements/adjustments",
        json=payload,
        headers=authorization_header(manager),
    )

    assert unauthorized.status_code == 403
    assert insufficient.status_code == 409
    assert insufficient.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 2
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_customer_return_adds_stock_and_records_auditable_movement(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="return-employee")
    product = insert_product(sessions, sku="RETURN-1", quantity_on_hand=3)

    response = client.post(
        "/api/v1/movements/returns",
        json={
            "product_id": product.id,
            "quantity": 2,
            "reason": "Customer returned unopened items",
        },
        headers=authorization_header(employee),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["movement_type"] == "RETURN"
    assert result["quantity_before"] == 3
    assert result["quantity_after"] == 5
    assert result["quantity_delta"] == 2
    assert result["reason"] == "Customer returned unopened items"
    assert result["employee_id"] == employee.id
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 5


def test_adjustments_and_returns_validate_positive_quantities_and_product_status(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="movement-validation-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="MOVEMENT-VALIDATION", quantity_on_hand=2)
    inactive = insert_product(
        sessions,
        sku="MOVEMENT-VALIDATION-INACTIVE",
        quantity_on_hand=2,
        is_active=False,
    )
    headers = authorization_header(manager)

    invalid_adjustment = client.post(
        "/api/v1/movements/adjustments",
        json={
            "product_id": product.id,
            "direction": "INCREASE",
            "quantity": 0,
            "reason": "Invalid quantity",
        },
        headers=headers,
    )
    invalid_return = client.post(
        "/api/v1/movements/returns",
        json={"product_id": product.id, "quantity": -1},
        headers=headers,
    )
    inactive_adjustment = client.post(
        "/api/v1/movements/adjustments",
        json={
            "product_id": inactive.id,
            "direction": "INCREASE",
            "quantity": 1,
            "reason": "Inactive product",
        },
        headers=headers,
    )
    inactive_return = client.post(
        "/api/v1/movements/returns",
        json={"product_id": inactive.id, "quantity": 1},
        headers=headers,
    )

    assert invalid_adjustment.status_code == 422
    assert invalid_return.status_code == 422
    assert inactive_adjustment.status_code == 409
    assert inactive_adjustment.json()["error"]["code"] == "PRODUCT_INACTIVE"
    assert inactive_return.status_code == 409
    assert inactive_return.json()["error"]["code"] == "PRODUCT_INACTIVE"
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 2
        assert session.get(Product, inactive.id).quantity_on_hand == 2
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_product_history_and_filtered_inventory_history_include_new_movement_types(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="movement-history-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="HISTORY-ADJUST", quantity_on_hand=6)
    headers = authorization_header(manager)
    created = client.post(
        "/api/v1/movements/adjustments",
        json={
            "product_id": product.id,
            "direction": "DECREASE",
            "quantity": 2,
            "reason": "Count correction",
        },
        headers=headers,
    )
    assert created.status_code == 201

    product_history = client.get(
        f"/api/v1/products/{product.id}/movements",
        params={"movement_type": "ADJUSTMENT"},
        headers=headers,
    )
    filtered_history = client.get(
        "/api/v1/movements",
        params={
            "product_id": product.id,
            "movement_type": "ADJUSTMENT",
            "employee_id": manager.id,
        },
        headers=headers,
    )
    detail = client.get(
        f"/api/v1/movements/{created.json()['id']}",
        headers=headers,
    )

    assert product_history.status_code == 200
    assert product_history.json()["total"] == 1
    assert filtered_history.status_code == 200
    assert filtered_history.json()["total"] == 1
    assert detail.json()["quantity_before"] == 6
    assert detail.json()["quantity_after"] == 4
    assert detail.json()["notes"] == "Count correction"


def test_adjustment_insert_failure_rolls_back_stock_and_history(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    _, sessions = api
    manager = insert_user(
        sessions,
        username="adjustment-rollback",
        role=UserRole.INVENTORY_MANAGER,
    )
    product = insert_product(sessions, sku="ADJUST-ROLLBACK", quantity_on_hand=5)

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
        with sessions() as session:
            request = StockAdjustmentCreate(
                product_id=product.id,
                direction=AdjustmentDirection.DECREASE,
                quantity=2,
                reason="Test rollback",
            )
            with pytest.raises(HTTPException) as error:
                record_stock_adjustment(session, request, manager)
            assert error.value.status_code == 409
            assert session.get(Product, product.id).quantity_on_hand == 5
            assert session.scalar(
                select(func.count()).select_from(InventoryMovement)
            ) == 0
    finally:
        event.remove(Session, "before_flush", fail_movement_flush)


def test_legacy_movements_keep_unknown_stock_snapshots_null(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="legacy-movement")
    product = insert_product(sessions, sku="LEGACY-MOVEMENT", quantity_on_hand=2)
    with sessions.begin() as session:
        movement = InventoryMovement(
            product_id=product.id,
            user_id=employee.id,
            movement_type="OUT",
            quantity=1,
        )
        session.add(movement)
        session.flush()
        movement_id = movement.id

    response = client.get(
        f"/api/v1/movements/{movement_id}",
        headers=authorization_header(employee),
    )

    assert response.status_code == 200
    assert response.json()["quantity_before"] is None
    assert response.json()["quantity_after"] is None
    assert response.json()["quantity_delta"] is None


@pytest.mark.parametrize("quantity", [0, -1])
def test_nonpositive_quantities_are_rejected(
    api: tuple[TestClient, sessionmaker[Session]],
    quantity: int,
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="employee")
    product = insert_product(sessions, sku="INVALID-QTY", quantity_on_hand=5)

    response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="IN",
        quantity=quantity,
    )

    assert response.status_code == 422
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 5
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_insufficient_stock_inactive_and_missing_products_are_rejected(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="employee")
    product = insert_product(sessions, sku="LOW-STOCK", quantity_on_hand=2)
    inactive = insert_product(
        sessions,
        sku="INACTIVE",
        quantity_on_hand=4,
        is_active=False,
    )

    insufficient = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="OUT",
        quantity=3,
    )
    inactive_response = post_movement(
        client,
        employee,
        product_id=inactive.id,
        movement_type="IN",
        quantity=1,
    )
    missing_response = post_movement(
        client,
        employee,
        product_id=999999,
        movement_type="IN",
        quantity=1,
    )

    assert insufficient.status_code == 409
    assert insufficient.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    assert inactive_response.status_code == 409
    assert inactive_response.json()["error"]["code"] == "PRODUCT_INACTIVE"
    assert missing_response.status_code == 404
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 2
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_in_movement_cannot_overflow_database_integer_stock(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="overflow")
    product = insert_product(
        sessions,
        sku="MAX-STOCK",
        quantity_on_hand=2_147_483_640,
    )

    response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="IN",
        quantity=10,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "STOCK_LIMIT_EXCEEDED"
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 2_147_483_640
        assert session.scalar(
            select(func.count()).select_from(InventoryMovement)
        ) == 0


def test_movement_quantity_cannot_exceed_database_integer_range(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="large")
    product = insert_product(sessions, sku="LARGE-QTY", quantity_on_hand=0)

    response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="IN",
        quantity=2_147_483_648,
    )

    assert response.status_code == 422
    with sessions() as session:
        assert session.get(Product, product.id).quantity_on_hand == 0


def test_employee_cannot_supply_actor_or_stock_balance(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(sessions, username="employee")
    product = insert_product(sessions, sku="NO-SPOOF", quantity_on_hand=1)

    response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="IN",
        quantity=2,
        user_id=999,
    )
    balance_response = post_movement(
        client,
        employee,
        product_id=product.id,
        movement_type="IN",
        quantity=2,
        quantity_on_hand=999,
    )

    assert response.status_code == 422
    assert balance_response.status_code == 422
    assert client.post("/api/v1/movements").status_code == 401
    assert client.get("/api/v1/movements").status_code == 401


def test_movement_history_filters_and_pagination(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    first_employee = insert_user(sessions, username="first")
    second_employee = insert_user(sessions, username="second")
    first_product = insert_product(
        sessions,
        sku="HISTORY-1",
        quantity_on_hand=5,
    )
    second_product = insert_product(
        sessions,
        sku="HISTORY-2",
        quantity_on_hand=5,
    )
    post_movement(
        client,
        first_employee,
        product_id=first_product.id,
        movement_type="IN",
        quantity=1,
    )
    post_movement(
        client,
        first_employee,
        product_id=second_product.id,
        movement_type="OUT",
        quantity=1,
    )
    post_movement(
        client,
        second_employee,
        product_id=first_product.id,
        movement_type="IN",
        quantity=2,
    )
    headers = authorization_header(first_employee)
    from_time = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    to_time = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    all_movements = client.get(
        "/api/v1/movements",
        params={"page": 1, "page_size": 2},
        headers=headers,
    )
    by_product = client.get(
        "/api/v1/movements",
        params={"product_id": first_product.id},
        headers=headers,
    )
    by_type = client.get(
        "/api/v1/movements",
        params={"movement_type": "OUT"},
        headers=headers,
    )
    by_employee = client.get(
        "/api/v1/movements",
        params={"employee_id": second_employee.id},
        headers=headers,
    )
    by_dates = client.get(
        "/api/v1/movements",
        params={"from": from_time, "to": to_time},
        headers=headers,
    )

    assert all_movements.status_code == 200
    assert all_movements.json()["total"] == 3
    assert len(all_movements.json()["items"]) == 2
    assert by_product.json()["total"] == 2
    assert by_type.json()["total"] == 1
    assert by_employee.json()["total"] == 1
    assert by_employee.json()["items"][0]["employee_id"] == second_employee.id
    assert by_dates.json()["total"] == 3


def test_failed_movement_insert_rolls_back_stock_update(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    _, sessions = api
    employee = insert_user(sessions, username="rollback")
    product = insert_product(
        sessions,
        sku="ROLLBACK",
        quantity_on_hand=5,
    )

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
        with sessions() as session:
            request = MovementCreate(
                product_id=product.id,
                movement_type=MovementOperation.OUT,
                quantity=3,
            )
            with pytest.raises(HTTPException) as error:
                record_movement(session, request, employee)
            assert error.value.status_code == 409
            assert session.get(Product, product.id).quantity_on_hand == 5
            assert session.scalar(
                select(func.count()).select_from(InventoryMovement)
            ) == 0
    finally:
        event.remove(Session, "before_flush", fail_movement_flush)
