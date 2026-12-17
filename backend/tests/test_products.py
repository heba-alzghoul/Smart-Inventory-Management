from collections.abc import Iterator
from decimal import Decimal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.security as security
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Category, Product, User, UserRole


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


def product_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "Widget",
        "sku": "WIDGET-1",
        "category_id": 1,
        "cost_price": "10.00",
        "selling_price": "15.00",
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    ("role", "expected_status"),
    [
        (UserRole.ADMIN, 201),
        (UserRole.INVENTORY_MANAGER, 201),
        (UserRole.EMPLOYEE, 403),
    ],
)
def test_product_creation_permissions_and_generated_defaults(
    api: tuple[TestClient, sessionmaker[Session]],
    role: UserRole,
    expected_status: int,
) -> None:
    client, sessions = api
    user = insert_user(sessions, username=role.value.lower(), role=role)

    response = client.post(
        "/api/v1/products",
        json=product_payload(),
        headers=authorization_header(user),
    )

    assert response.status_code == expected_status
    if expected_status == 201:
        product = response.json()
        assert product["quantity_on_hand"] == 0
        assert product["minimum_stock_level"] == 0
        assert product["is_active"] is True
        assert str(UUID(product["qr_token"])) == product["qr_token"]


def test_product_listing_search_filter_pagination_and_qr_lookup(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    employee = insert_user(
        sessions,
        username="employee",
        role=UserRole.EMPLOYEE,
    )
    manager_headers = authorization_header(manager)
    employee_headers = authorization_header(employee)

    drinkware = client.post(
        "/api/v1/categories",
        json={"name": "Drinkware"},
        headers=manager_headers,
    ).json()
    stationery = client.post(
        "/api/v1/categories",
        json={"name": "Stationery"},
        headers=manager_headers,
    ).json()
    created = []
    for payload in [
        product_payload(
            name="Travel Mug",
            sku="MUG-001",
            category_id=drinkware["id"],
        ),
        product_payload(
            name="Coffee Mug",
            sku="MUG-002",
            category_id=drinkware["id"],
        ),
        product_payload(
            name="Notebook",
            sku="NOTE-001",
            category_id=stationery["id"],
        ),
    ]:
        response = client.post(
            "/api/v1/products",
            json=payload,
            headers=manager_headers,
        )
        assert response.status_code == 201
        created.append(response.json())

    search_by_name = client.get(
        "/api/v1/products",
        params={"search": "mug"},
        headers=employee_headers,
    )
    assert search_by_name.status_code == 200
    assert search_by_name.json()["total"] == 2

    search_by_sku = client.get(
        "/api/v1/products",
        params={"search": "NOTE-001"},
        headers=employee_headers,
    )
    assert search_by_sku.json()["total"] == 1
    assert search_by_sku.json()["items"][0]["name"] == "Notebook"

    second_page = client.get(
        "/api/v1/products",
        params={
            "category_id": drinkware["id"],
            "page": 2,
            "page_size": 1,
        },
        headers=employee_headers,
    )
    assert second_page.json()["total"] == 2
    assert len(second_page.json()["items"]) == 1
    assert second_page.json()["items"][0]["id"] == created[1]["id"]
    assert second_page.json()["items"][0]["category_name"] == "Drinkware"

    detail = client.get(
        f"/api/v1/products/{created[0]['id']}",
        headers=employee_headers,
    )
    assert detail.status_code == 200
    assert detail.json()["name"] == "Travel Mug"

    qr_token = created[0]["qr_token"]
    qr_lookup = client.get(
        f"/api/v1/products/qr/{qr_token}",
        headers=employee_headers,
    )
    assert qr_lookup.status_code == 200
    assert qr_lookup.json()["id"] == created[0]["id"]
    assert client.get(f"/api/v1/products/qr/{qr_token}").status_code == 401


def test_product_update_rejects_sku_and_inventory_edits(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    employee = insert_user(
        sessions,
        username="employee",
        role=UserRole.EMPLOYEE,
    )
    manager_headers = authorization_header(manager)
    first = client.post(
        "/api/v1/products",
        json=product_payload(),
        headers=manager_headers,
    ).json()
    second = client.post(
        "/api/v1/products",
        json=product_payload(name="Other", sku="WIDGET-2"),
        headers=manager_headers,
    ).json()

    duplicate_create = client.post(
        "/api/v1/products",
        json=product_payload(name="Duplicate", sku="widget-1"),
        headers=manager_headers,
    )
    assert duplicate_create.status_code == 409
    assert duplicate_create.json()["error"]["code"] == "PRODUCT_SKU_IN_USE"

    duplicate_update = client.patch(
        f"/api/v1/products/{second['id']}",
        json={"sku": "WIDGET-1"},
        headers=manager_headers,
    )
    unique_sku_update = client.patch(
        f"/api/v1/products/{first['id']}",
        json={"sku": "WIDGET-3"},
        headers=manager_headers,
    )
    assert duplicate_update.status_code == 422
    assert unique_sku_update.status_code == 422

    inventory_edit = client.patch(
        f"/api/v1/products/{first['id']}",
        json={"quantity_on_hand": 20},
        headers=manager_headers,
    )
    assert inventory_edit.status_code == 422

    valid_update = client.patch(
        f"/api/v1/products/{first['id']}",
        json={"name": "Updated Widget", "description": None},
        headers=manager_headers,
    )
    assert valid_update.status_code == 200
    assert valid_update.json()["name"] == "Updated Widget"
    assert valid_update.json()["description"] is None
    with sessions() as session:
        assert session.get(Product, first["id"]).sku == "WIDGET-1"
        assert session.get(Product, second["id"]).sku == "WIDGET-2"

    forbidden_update = client.patch(
        f"/api/v1/products/{first['id']}",
        json={"name": "Employee Edit"},
        headers=authorization_header(employee),
    )
    assert forbidden_update.status_code == 403


@pytest.mark.parametrize(
    "invalid_field",
    [
        {"cost_price": "-0.01"},
        {"selling_price": "-0.01"},
        {"minimum_stock_level": -1},
        {"minimum_stock_level": 2_147_483_648},
    ],
)
def test_product_creation_validates_prices_and_stock_threshold(
    api: tuple[TestClient, sessionmaker[Session]],
    invalid_field: dict[str, Decimal | int | str],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )

    response = client.post(
        "/api/v1/products",
        json=product_payload(**invalid_field),
        headers=authorization_header(manager),
    )

    assert response.status_code == 422


def test_product_creation_requires_sku(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    payload = product_payload()
    del payload["sku"]

    response = client.post(
        "/api/v1/products",
        json=payload,
        headers=authorization_header(manager),
    )

    assert response.status_code == 422


def test_product_creation_requires_managed_category_id(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)
    missing_id = product_payload()
    del missing_id["category_id"]
    legacy_text = product_payload(category="General")

    assert (
        client.post("/api/v1/products", json=missing_id, headers=headers).status_code
        == 422
    )
    assert (
        client.post("/api/v1/products", json=legacy_text, headers=headers).status_code
        == 422
    )


def test_product_creation_accepts_maximum_stock_threshold(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )

    response = client.post(
        "/api/v1/products",
        json=product_payload(minimum_stock_level=2_147_483_647),
        headers=authorization_header(manager),
    )

    assert response.status_code == 201
    assert response.json()["minimum_stock_level"] == 2_147_483_647


def test_product_update_validates_stock_threshold_range(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)
    created = client.post(
        "/api/v1/products",
        json=product_payload(),
        headers=headers,
    ).json()

    maximum = client.patch(
        f"/api/v1/products/{created['id']}",
        json={"minimum_stock_level": 2_147_483_647},
        headers=headers,
    )
    negative = client.patch(
        f"/api/v1/products/{created['id']}",
        json={"minimum_stock_level": -1},
        headers=headers,
    )
    excessive = client.patch(
        f"/api/v1/products/{created['id']}",
        json={"minimum_stock_level": 2_147_483_648},
        headers=headers,
    )

    assert maximum.status_code == 200
    assert maximum.json()["minimum_stock_level"] == 2_147_483_647
    assert negative.status_code == 422
    assert excessive.status_code == 422
    with sessions() as session:
        assert (
            session.get(Product, created["id"]).minimum_stock_level
            == 2_147_483_647
        )


def test_delete_deactivates_product_and_preserves_record(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)
    created = client.post(
        "/api/v1/products",
        json=product_payload(),
        headers=headers,
    ).json()

    response = client.delete(
        f"/api/v1/products/{created['id']}",
        headers=headers,
    )

    assert response.status_code == 204
    with sessions() as session:
        product = session.scalar(
            select(Product).where(Product.id == created["id"])
        )
        assert product is not None
        assert product.is_active is False
    assert client.get(
        f"/api/v1/products/{created['id']}",
        headers=headers,
    ).status_code == 404
    assert client.get(
        f"/api/v1/products/qr/{created['qr_token']}",
        headers=headers,
    ).status_code == 404
