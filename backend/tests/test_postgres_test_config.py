import pytest
from sqlalchemy.engine import URL

from postgres_test_config import (
    POSTGRES_TEST_DATABASE,
    POSTGRES_TEST_DATABASE_URL_ENV,
    get_postgres_test_database_url,
)


def set_test_database_url(monkeypatch: pytest.MonkeyPatch, database: str) -> None:
    monkeypatch.setenv(
        POSTGRES_TEST_DATABASE_URL_ENV,
        f"postgresql+psycopg://localhost:5432/{database}",
    )


def test_postgres_test_database_url_accepts_exact_test_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_test_database_url(monkeypatch, POSTGRES_TEST_DATABASE)

    url = get_postgres_test_database_url()

    assert isinstance(url, URL)
    assert url.database == POSTGRES_TEST_DATABASE


@pytest.mark.parametrize(
    "database",
    ["smart_inventory-db", "another_database"],
)
def test_postgres_test_database_url_rejects_non_test_database(
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    set_test_database_url(monkeypatch, database)

    with pytest.raises(RuntimeError, match="must target"):
        get_postgres_test_database_url()


def test_postgres_test_database_url_does_not_fall_back_to_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(POSTGRES_TEST_DATABASE_URL_ENV, raising=False)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://localhost:5432/smart_inventory-db",
    )

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL must be set"):
        get_postgres_test_database_url()
