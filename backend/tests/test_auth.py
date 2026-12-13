from collections.abc import Iterator

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from pydantic import SecretStr

import app.core.security as security
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import User, UserRole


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
    is_active: bool = True,
) -> User:
    with sessions() as session:
        user = User(
            full_name=f"{username.title()} User",
            username=username.lower(),
            email=f"{username.lower()}@example.com",
            hashed_password=security.hash_password(TEST_PASSWORD),
            role=role,
            is_active=is_active,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user


def authorization_header(user: User) -> dict[str, str]:
    token, _ = security.create_access_token(user.id, user.role)
    return {"Authorization": f"Bearer {token}"}


def test_login_and_me_expose_only_safe_user_fields(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    user = insert_user(sessions, username="employee", role=UserRole.EMPLOYEE)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "EMPLOYEE", "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    token_data = jwt.decode(
        response.json()["access_token"],
        TEST_SIGNING_SECRET,
        algorithms=["HS256"],
    )
    assert token_data["sub"] == str(user.id)
    assert token_data["role"] == UserRole.EMPLOYEE.value
    assert response.json()["expires_in"] == 1800

    me_response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {response.json()['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["username"] == "employee"
    assert "hashed_password" not in me_response.json()

    email_login = client.post(
        "/api/v1/auth/login",
        json={        "login": user.email, "password": TEST_PASSWORD},
    )
    assert email_login.status_code == 200


def test_invalid_credentials_do_not_reveal_user_existence(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    insert_user(sessions, username="employee", role=UserRole.EMPLOYEE)

    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"username": "employee", "password": "incorrect-password"},
    )
    unknown_username = client.post(
        "/api/v1/auth/login",
        json={"username": "unknown", "password": "incorrect-password"},
    )

    assert wrong_password.status_code == unknown_username.status_code == 401
    assert wrong_password.json() == unknown_username.json()


def test_missing_invalid_and_inactive_authentication_is_rejected(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    inactive_user = insert_user(
        sessions,
        username="inactive",
        role=UserRole.EMPLOYEE,
        is_active=False,
    )

    missing_token = client.get("/api/v1/auth/me")
    invalid_token = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    inactive_login = client.post(
        "/api/v1/auth/login",
        json={"username": "inactive", "password": TEST_PASSWORD},
    )
    inactive_token = client.get(
        "/api/v1/auth/me",
        headers=authorization_header(inactive_user),
    )

    assert missing_token.status_code == 401
    assert invalid_token.status_code == 401
    assert inactive_login.status_code == 401
    assert inactive_token.status_code == 401


@pytest.mark.parametrize(
    ("role", "expected_status"),
    [
        (UserRole.ADMIN, 200),
        (UserRole.INVENTORY_MANAGER, 403),
        (UserRole.EMPLOYEE, 403),
    ],
)
def test_only_admins_can_manage_accounts(
    api: tuple[TestClient, sessionmaker[Session]],
    role: UserRole,
    expected_status: int,
) -> None:
    client, sessions = api
    user = insert_user(sessions, username=role.value.lower(), role=role)

    response = client.get(
        "/api/v1/users",
        headers=authorization_header(user),
    )

    assert response.status_code == expected_status


def test_admin_can_create_list_view_update_and_deactivate_accounts(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    admin = insert_user(sessions, username="admin", role=UserRole.ADMIN)
    headers = authorization_header(admin)
    create_response = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "New Employee",
            "username": "New.Employee",
            "email": "NEW.EMPLOYEE@example.com",
            "password": "Another-valid-password-2026",
        },
    )

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["username"] == "new.employee"
    assert created["email"] == "new.employee@example.com"
    assert created["role"] == UserRole.EMPLOYEE.value
    assert "hashed_password" not in created

    with sessions() as session:
        stored_user = session.get(User, created["id"])
        assert stored_user is not None
        assert stored_user.hashed_password != "Another-valid-password-2026"
        assert security.verify_password(
            "Another-valid-password-2026",
            stored_user.hashed_password,
        )

    list_response = client.get("/api/v1/users", headers=headers)
    assert list_response.json()["total"] == 2
    assert all(
        "hashed_password" not in item
        for item in list_response.json()["items"]
    )
    detail_response = client.get(
        f"/api/v1/users/{created['id']}",
        headers=headers,
    )
    assert detail_response.status_code == 200
    assert "hashed_password" not in detail_response.json()

    update_response = client.patch(
        f"/api/v1/users/{created['id']}",
        headers=headers,
        json={
            "full_name": "Updated Employee",
            "role": UserRole.INVENTORY_MANAGER.value,
        },
    )
    assert update_response.status_code == 200
    assert update_response.json()["role"] == UserRole.INVENTORY_MANAGER.value
    assert "hashed_password" not in update_response.json()

    deactivate_response = client.patch(
        f"/api/v1/users/{created['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert deactivate_response.status_code == 200
    assert deactivate_response.json()["is_active"] is False


@pytest.mark.parametrize(
    "changes",
    [
        {"is_active": False},
        {"role": UserRole.EMPLOYEE.value},
    ],
)
def test_final_active_admin_cannot_be_deactivated_or_demoted(
    api: tuple[TestClient, sessionmaker[Session]],
    changes: dict[str, bool | str],
) -> None:
    client, sessions = api
    admin = insert_user(sessions, username="admin", role=UserRole.ADMIN)

    response = client.patch(
        f"/api/v1/users/{admin.id}",
        headers=authorization_header(admin),
        json=changes,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "FINAL_ADMIN_REQUIRED"


def test_validation_errors_do_not_echo_passwords(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, sessions = api
    admin = insert_user(sessions, username="admin", role=UserRole.ADMIN)
    password = "too-short"

    response = client.post(
        "/api/v1/users",
        headers=authorization_header(admin),
        json={
            "full_name": "New Employee",
            "username": "new-employee",
            "email": "new@example.com",
            "password": password,
        },
    )

    assert response.status_code == 422
    assert password not in response.text
