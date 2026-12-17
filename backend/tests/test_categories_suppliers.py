from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.security as security
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Product, User, UserRole
from app.schemas.categories import CategoryCreate
from app.schemas.suppliers import SupplierCreate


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
    *,
    name: str = "General",
) -> dict[str, object]:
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
    *,
    name: str = "Supplier",
) -> dict[str, object]:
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
    category_id: int,
    supplier_id: int | None = None,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/products",
        json={
            "name": "Product",
            "sku": "PRODUCT-1",
            "category_id": category_id,
            "supplier_id": supplier_id,
            "cost_price": "1.00",
            "selling_price": "2.00",
        },
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def test_category_and_supplier_schemas_normalize_required_names() -> None:
    assert CategoryCreate(name="  Tools  ").name == "Tools"
    assert SupplierCreate(name="  Supplier  ").name == "Supplier"


@pytest.mark.parametrize(
    ("role", "expected_status"),
    [
        (UserRole.ADMIN, 201),
        (UserRole.INVENTORY_MANAGER, 201),
        (UserRole.EMPLOYEE, 403),
    ],
)
def test_category_and_supplier_management_permissions(
    api: tuple[TestClient, sessionmaker[Session]],
    role: UserRole,
    expected_status: int,
) -> None:
    client, sessions = api
    user = insert_user(sessions, username=role.value.lower(), role=role)
    headers = authorization_header(user)

    assert client.get("/api/v1/categories", headers=headers).status_code == 200
    assert client.get("/api/v1/suppliers", headers=headers).status_code == 200
    assert (
        client.post(
            "/api/v1/categories",
            json={"name": f"{role.value} category"},
            headers=headers,
        ).status_code
        == expected_status
    )
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"name": f"{role.value} supplier"},
            headers=headers,
        ).status_code
        == expected_status
    )
    if expected_status == 201:
        category = client.post(
            "/api/v1/categories",
            json={"name": "Permission category"},
            headers=headers,
        ).json()
        supplier = client.post(
            "/api/v1/suppliers",
            json={"name": "Permission supplier"},
            headers=headers,
        ).json()
        assert (
            client.patch(
                f"/api/v1/categories/{category['id']}",
                json={"description": "Updated"},
                headers=headers,
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/suppliers/{supplier['id']}",
                json={"contact_person": "Updated"},
                headers=headers,
            ).status_code
            == 200
        )
        assert (
            client.delete(
                f"/api/v1/categories/{category['id']}",
                headers=headers,
            ).status_code
            == 204
        )
        assert (
            client.delete(
                f"/api/v1/suppliers/{supplier['id']}",
                headers=headers,
            ).status_code
            == 204
        )
    else:
        admin = insert_user(
            sessions,
            username="permission-admin",
            role=UserRole.ADMIN,
        )
        admin_headers = authorization_header(admin)
        category = create_category(
            client,
            admin_headers,
            name="Protected category",
        )
        supplier = create_supplier(
            client,
            admin_headers,
            name="Protected supplier",
        )
        assert client.patch(
            f"/api/v1/categories/{category['id']}",
            json={"description": "Forbidden"},
            headers=headers,
        ).status_code == 403
        assert client.patch(
            f"/api/v1/suppliers/{supplier['id']}",
            json={"contact_person": "Forbidden"},
            headers=headers,
        ).status_code == 403
        assert client.delete(
            f"/api/v1/categories/{category['id']}",
            headers=headers,
        ).status_code == 403
        assert client.delete(
            f"/api/v1/suppliers/{supplier['id']}",
            headers=headers,
        ).status_code == 403


def test_category_crud_exact_uniqueness_and_deactivation(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="category-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)

    created = client.post(
        "/api/v1/categories",
        json={"name": "Tools", "description": "Hand tools"},
        headers=headers,
    )
    assert created.status_code == 201
    category_id = created.json()["id"]

    duplicate = client.post(
        "/api/v1/categories",
        json={"name": "Tools"},
        headers=headers,
    )
    case_distinct = client.post(
        "/api/v1/categories",
        json={"name": "tools"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "CATEGORY_NAME_IN_USE"
    assert case_distinct.status_code == 201

    updated = client.patch(
        f"/api/v1/categories/{category_id}",
        json={"name": "Hardware", "description": None},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Hardware"
    assert updated.json()["description"] is None
    assert (
        client.get(
            f"/api/v1/categories/{category_id}",
            headers=headers,
        ).json()["name"]
        == "Hardware"
    )

    listing = client.get(
        "/api/v1/categories",
        params={"is_active": True},
        headers=headers,
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 2

    deactivated = client.delete(
        f"/api/v1/categories/{category_id}",
        headers=headers,
    )
    assert deactivated.status_code == 204
    assert (
        client.get(
            f"/api/v1/categories/{category_id}",
            headers=headers,
        ).json()["is_active"]
        is False
    )


def test_category_cannot_be_deactivated_while_active_product_uses_it(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="category-owner",
        role=UserRole.ADMIN,
    )
    headers = authorization_header(manager)
    category = create_category(client, headers)
    product = create_product(
        client,
        headers,
        category_id=category["id"],
    )
    renamed = client.patch(
        f"/api/v1/categories/{category['id']}",
        json={"name": "Reclassified"},
        headers=headers,
    )
    assert renamed.status_code == 200

    response = client.delete(
        f"/api/v1/categories/{category['id']}",
        headers=headers,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CATEGORY_IN_USE"
    assert (
        client.get(
            f"/api/v1/products/{product['id']}",
            headers=headers,
        ).json()["category_name"]
        == "Reclassified"
    )
    with sessions() as session:
        assert session.get(Product, product["id"]).legacy_category == "Reclassified"


def test_supplier_crud_duplicate_names_and_product_relationships(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="supplier-manager",
        role=UserRole.INVENTORY_MANAGER,
    )
    headers = authorization_header(manager)
    category = create_category(client, headers)

    first = client.post(
        "/api/v1/suppliers",
        json={
            "name": "Acme",
            "contact_person": "Alex",
            "email": "alex@example.com",
            "phone": "+1 555 0100",
            "address": "One Main Street",
        },
        headers=headers,
    )
    second = client.post(
        "/api/v1/suppliers",
        json={"name": "Acme"},
        headers=headers,
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]

    supplier_id = first.json()["id"]
    updated = client.patch(
        f"/api/v1/suppliers/{supplier_id}",
        json={
            "contact_person": "Taylor",
            "email": "taylor@example.com",
            "phone": None,
            "address": None,
        },
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["contact_person"] == "Taylor"
    assert updated.json()["phone"] is None
    assert updated.json()["address"] is None
    assert (
        client.get(
            f"/api/v1/suppliers/{supplier_id}",
            headers=headers,
        ).json()["email"]
        == "taylor@example.com"
    )

    product = create_product(
        client,
        headers,
        category_id=category["id"],
        supplier_id=supplier_id,
    )
    assert product["category_id"] == category["id"]
    assert product["category_name"] == "General"
    assert product["supplier_id"] == supplier_id
    assert product["supplier_name"] == "Acme"

    deactivated = client.delete(
        f"/api/v1/suppliers/{supplier_id}",
        headers=headers,
    )
    assert deactivated.status_code == 204
    product_after_deactivation = client.get(
        f"/api/v1/products/{product['id']}",
        headers=headers,
    )
    assert product_after_deactivation.status_code == 200
    assert product_after_deactivation.json()["supplier_name"] == "Acme"
    assert (
        client.get(
            f"/api/v1/suppliers/{supplier_id}",
            headers=headers,
        ).json()["is_active"]
        is False
    )


def test_products_reject_missing_or_inactive_category_and_supplier_references(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="reference-manager",
        role=UserRole.ADMIN,
    )
    headers = authorization_header(manager)
    category = create_category(client, headers)
    supplier = create_supplier(client, headers)

    invalid_category = client.post(
        "/api/v1/products",
        json={
            "name": "Invalid category",
            "sku": "INVALID-CATEGORY",
            "category_id": 9999,
            "cost_price": "1.00",
            "selling_price": "2.00",
        },
        headers=headers,
    )
    assert invalid_category.status_code == 422
    assert (
        invalid_category.json()["error"]["code"]
        == "INVALID_CATEGORY_REFERENCE"
    )

    inactive_category = client.delete(
        f"/api/v1/categories/{category['id']}",
        headers=headers,
    )
    assert inactive_category.status_code == 204
    inactive_category_product = client.post(
        "/api/v1/products",
        json={
            "name": "Inactive category",
            "sku": "INACTIVE-CATEGORY",
            "category_id": category["id"],
            "cost_price": "1.00",
            "selling_price": "2.00",
        },
        headers=headers,
    )
    assert inactive_category_product.status_code == 422

    active_category = create_category(client, headers, name="Office")
    invalid_supplier_product = client.post(
        "/api/v1/products",
        json={
            "name": "Invalid supplier",
            "sku": "INVALID-SUPPLIER",
            "category_id": active_category["id"],
            "supplier_id": 9999,
            "cost_price": "1.00",
            "selling_price": "2.00",
        },
        headers=headers,
    )
    assert invalid_supplier_product.status_code == 422
    assert (
        invalid_supplier_product.json()["error"]["code"]
        == "INVALID_SUPPLIER_REFERENCE"
    )

    client.delete(f"/api/v1/suppliers/{supplier['id']}", headers=headers)
    inactive_supplier_product = client.post(
        "/api/v1/products",
        json={
            "name": "Inactive supplier",
            "sku": "INACTIVE-SUPPLIER",
            "category_id": active_category["id"],
            "supplier_id": supplier["id"],
            "cost_price": "1.00",
            "selling_price": "2.00",
        },
        headers=headers,
    )
    assert inactive_supplier_product.status_code == 422


def test_product_update_changes_category_and_can_clear_supplier(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    manager = insert_user(
        sessions,
        username="product-reference-manager",
        role=UserRole.ADMIN,
    )
    headers = authorization_header(manager)
    first_category = create_category(client, headers, name="First")
    second_category = create_category(client, headers, name="Second")
    supplier = create_supplier(client, headers)
    product = create_product(
        client,
        headers,
        category_id=first_category["id"],
        supplier_id=supplier["id"],
    )

    updated = client.patch(
        f"/api/v1/products/{product['id']}",
        json={
            "category_id": second_category["id"],
            "supplier_id": None,
        },
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["category_id"] == second_category["id"]
    assert updated.json()["category_name"] == "Second"
    assert updated.json()["supplier_id"] is None
    assert updated.json()["supplier_name"] is None

    invalid_update = client.patch(
        f"/api/v1/products/{product['id']}",
        json={"category_id": 9999},
        headers=headers,
    )
    assert invalid_update.status_code == 422
