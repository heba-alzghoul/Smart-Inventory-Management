from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.security as security
import app.services.products as product_service
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Category, Product, Supplier, User, UserRole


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
    role: UserRole,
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


def authorization_header(user: User) -> dict[str, str]:
    token, _ = security.create_access_token(user.id, user.role)
    return {"Authorization": f"Bearer {token}"}


def create_category(
    client: TestClient,
    headers: dict[str, str],
    name: str,
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/categories",
        json={"name": name},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def create_supplier(
    client: TestClient,
    headers: dict[str, str],
    name: str,
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/suppliers",
        json={"name": name},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def create_product(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str,
    sku: str,
    category_id: int,
    supplier_id: int | None = None,
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/products",
        json={
            "name": name,
            "sku": sku,
            "category_id": category_id,
            "supplier_id": supplier_id,
            "cost_price": "1.00",
            "selling_price": "2.00",
        },
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def set_product_stock(
    sessions: sessionmaker[Session],
    product_id: int,
    *,
    quantity: int,
    minimum: int,
) -> None:
    with sessions.begin() as session:
        product = session.get(Product, product_id)
        assert product is not None
        product.quantity_on_hand = quantity
        product.minimum_stock_level = minimum


def test_dashboard_summary_thresholds_active_records_and_names(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="dashboard-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)
    active_category = create_category(client, headers, "Tools")
    inactive_category = create_category(client, headers, "Retired")
    active_supplier = create_supplier(client, headers, "Acme")
    inactive_supplier = create_supplier(client, headers, "Old supplier")

    zero = create_product(
        client,
        headers,
        name="Zero stock",
        sku="ZERO-1",
        category_id=active_category["id"],
        supplier_id=active_supplier["id"],
    )
    at_minimum = create_product(
        client,
        headers,
        name="At minimum",
        sku="MIN-1",
        category_id=active_category["id"],
    )
    above_minimum = create_product(
        client,
        headers,
        name="Above minimum",
        sku="ABOVE-1",
        category_id=active_category["id"],
    )
    inactive_product = create_product(
        client,
        headers,
        name="Inactive product",
        sku="INACTIVE-1",
        category_id=active_category["id"],
    )
    assert client.delete(
        f"/api/v1/products/{inactive_product['id']}",
        headers=headers,
    ).status_code == 204

    set_product_stock(sessions, zero["id"], quantity=0, minimum=0)
    set_product_stock(sessions, at_minimum["id"], quantity=5, minimum=5)
    set_product_stock(sessions, above_minimum["id"], quantity=6, minimum=5)

    with sessions.begin() as session:
        category = session.get(Category, inactive_category["id"])
        supplier = session.get(Supplier, inactive_supplier["id"])
        assert category is not None and supplier is not None
        category.is_active = False
        supplier.is_active = False

    response = client.get("/api/v1/dashboard/summary", headers=headers)

    assert response.status_code == 200
    result = response.json()
    assert result["summary"] == {
        "active_product_count": 3,
        "active_category_count": 1,
        "active_supplier_count": 1,
        "low_stock_product_count": 2,
        "total_inventory_quantity": 11,
    }
    low_stock = result["low_stock_products"]
    assert low_stock["total"] == 2
    assert [item["name"] for item in low_stock["items"]] == [
        "At minimum",
        "Zero stock",
    ]
    zero_item = next(item for item in low_stock["items"] if item["name"] == "Zero stock")
    assert zero_item["quantity_on_hand"] == zero_item["minimum_stock_level"] == 0
    assert zero_item["category_name"] == "Tools"
    assert zero_item["supplier_name"] == "Acme"
    assert all(item["name"] != "Inactive product" for item in low_stock["items"])


def test_dashboard_low_stock_search_and_pagination(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="dashboard-search",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)
    category = create_category(client, headers, "Search category")
    create_product(
        client,
        headers,
        name="Alpha gadget",
        sku="ALPHA-1",
        category_id=category["id"],
    )
    create_product(
        client,
        headers,
        name="Alpha kit",
        sku="ALPHA-2",
        category_id=category["id"],
    )
    create_product(
        client,
        headers,
        name="Beta item",
        sku="BETA-1",
        category_id=category["id"],
    )

    response = client.get(
        "/api/v1/dashboard/summary",
        params={"search": "alpha", "page": 2, "page_size": 1},
        headers=headers,
    )

    assert response.status_code == 200
    low_stock = response.json()["low_stock_products"]
    assert low_stock["total"] == 2
    assert low_stock["page"] == 2
    assert low_stock["page_size"] == 1
    assert [item["name"] for item in low_stock["items"]] == ["Alpha kit"]

    sku_search = client.get(
        "/api/v1/dashboard/summary",
        params={"search": "BETA-1"},
        headers=headers,
    )
    assert sku_search.status_code == 200
    assert [
        item["sku"]
        for item in sku_search.json()["low_stock_products"]["items"]
    ] == ["BETA-1"]


@pytest.mark.parametrize(
    "role",
    [UserRole.ADMIN, UserRole.INVENTORY_MANAGER, UserRole.EMPLOYEE],
)
def test_dashboard_is_available_to_all_authenticated_roles(
    api: tuple[TestClient, sessionmaker[Session]],
    role: UserRole,
) -> None:
    client, sessions = api
    user = insert_user(
        sessions,
        username=f"dashboard-{role.value.lower()}",
        role=role,
    )

    response = client.get(
        "/api/v1/dashboard/summary",
        headers=authorization_header(user),
    )

    assert response.status_code == 200
    assert response.json()["summary"]["active_product_count"] == 0
    assert client.get("/api/v1/dashboard/summary").status_code == 401


def test_product_qr_png_encodes_existing_token_and_uses_authenticated_lookup(
    api: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="qr-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    employee = insert_user(
        sessions,
        username="qr-employee",
        role=UserRole.EMPLOYEE,
    )
    manager_headers = authorization_header(manager)
    employee_headers = authorization_header(employee)
    category = create_category(client, manager_headers, "QR category")
    product = create_product(
        client,
        manager_headers,
        name="QR product",
        sku="QR-1",
        category_id=category["id"],
    )

    encoded_values: list[str] = []
    original_make = product_service.qrcode.make

    def capture_data(data: str) -> Any:
        encoded_values.append(data)
        return original_make(data)

    monkeypatch.setattr(product_service.qrcode, "make", capture_data)
    qr_response = client.get(
        f"/api/v1/products/{product['id']}/qr",
        headers=employee_headers,
    )

    assert qr_response.status_code == 200
    assert qr_response.headers["content-type"] == "image/png"
    assert qr_response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert encoded_values == [product["qr_token"]]
    assert client.get(f"/api/v1/products/{product['id']}/qr").status_code == 401

    lookup = client.get(
        f"/api/v1/products/qr/{product['qr_token']}",
        headers=employee_headers,
    )
    assert lookup.status_code == 200
    assert lookup.json()["id"] == product["id"]


def test_product_qr_returns_not_found_for_unknown_product(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    employee = insert_user(
        sessions,
        username="qr-not-found",
        role=UserRole.EMPLOYEE,
    )

    response = client.get(
        "/api/v1/products/2147483647/qr",
        headers=authorization_header(employee),
    )

    assert response.status_code == 404


def test_dashboard_and_png_contracts_are_documented_in_openapi(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = api
    openapi = client.get("/openapi.json").json()

    dashboard = openapi["paths"]["/api/v1/dashboard/summary"]["get"]
    assert "DashboardResponse" in dashboard["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert {param["name"] for param in dashboard["parameters"]} >= {
        "page",
        "page_size",
        "search",
    }

    qr = openapi["paths"]["/api/v1/products/{product_id}/qr"]["get"]
    assert qr["responses"]["200"]["content"]["image/png"]["schema"] == {
        "type": "string",
        "format": "binary",
    }
