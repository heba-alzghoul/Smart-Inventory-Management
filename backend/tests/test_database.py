import pytest

import app.db.session as database_session
from app.db.session import create_db_engine
from app.db.base import Base
from app.models import UserRole


def test_user_model_metadata_has_required_columns_and_constraints() -> None:
    users = Base.metadata.tables["users"]

    assert {
        "id",
        "full_name",
        "username",
        "email",
        "hashed_password",
        "role",
        "is_active",
        "created_at",
        "updated_at",
    } == set(users.columns.keys())
    assert UserRole.ADMIN.value == "ADMIN"
    assert UserRole.INVENTORY_MANAGER.value == "INVENTORY_MANAGER"
    assert UserRole.EMPLOYEE.value == "EMPLOYEE"
    assert users.c.role.type.enums == [
        "ADMIN",
        "INVENTORY_MANAGER",
        "EMPLOYEE",
    ]
    assert {index.name for index in users.indexes} >= {
        "uq_users_username_ci",
        "uq_users_email_ci",
    }
    assert {
        str(index.expressions[0].compile(compile_kwargs={"literal_binds": True}))
        for index in users.indexes
    } >= {"lower(username)", "lower(email)"}
    assert users.c.created_at.type.timezone
    assert users.c.id.identity is not None
    assert users.c.id.identity.always
    assert users.c.is_active.server_default is not None
    assert users.c.created_at.server_default is not None
    assert users.c.updated_at.onupdate is not None


def test_engine_requires_configured_postgresql_url() -> None:
    with pytest.raises(RuntimeError, match="DATABASE_URL") as error:
        create_db_engine(
            "postgresql+psycopg://<user>:<password>@localhost:5432/smart_inventory-db"
        )

    assert "<user>" not in str(error.value)
    assert "<password>" not in str(error.value)


def test_engine_uses_safe_postgresql_connection_options() -> None:
    engine = create_db_engine(
        "postgresql+psycopg://test-user:test-password@localhost:5432/"
        "smart_inventory-db"
    )
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.hide_parameters
    finally:
        engine.dispose()


def test_database_dependency_closes_the_session(monkeypatch) -> None:
    class TrackedSession:
        closed = False

        def __enter__(self):
            return self

        def __exit__(self, *arguments):
            assert len(arguments) == 3
            self.closed = True

    session = TrackedSession()

    def session_factory(**kwargs):
        assert "bind" in kwargs
        return session

    monkeypatch.setattr(database_session, "get_engine", lambda: object())
    monkeypatch.setattr(database_session, "SessionLocal", session_factory)

    dependency = database_session.get_db()
    assert next(dependency) is session
    dependency.close()

    assert session.closed
