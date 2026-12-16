import os

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


POSTGRES_TEST_DATABASE = "smart_inventory_test_db"
POSTGRES_TEST_DATABASE_URL_ENV = "TEST_DATABASE_URL"


def get_postgres_test_database_url() -> URL:
    raw_url = os.environ.get(POSTGRES_TEST_DATABASE_URL_ENV, "")
    if not raw_url.strip():
        raise RuntimeError(
            f"{POSTGRES_TEST_DATABASE_URL_ENV} must be set for PostgreSQL "
            "integration tests."
        )

    try:
        url = make_url(raw_url)
    except ArgumentError:
        raise RuntimeError(
            f"{POSTGRES_TEST_DATABASE_URL_ENV} must be a valid PostgreSQL URL."
        ) from None

    if url.drivername != "postgresql+psycopg":
        raise RuntimeError(
            f"{POSTGRES_TEST_DATABASE_URL_ENV} must use PostgreSQL with psycopg."
        )

    if url.database != POSTGRES_TEST_DATABASE:
        raise RuntimeError(
            f"{POSTGRES_TEST_DATABASE_URL_ENV} must target "
            f"{POSTGRES_TEST_DATABASE!r}."
        )

    return url
