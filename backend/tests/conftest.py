from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from postgres_test_config import (
    POSTGRES_TEST_DATABASE,
    get_postgres_test_database_url,
)


@pytest.fixture
def postgres_test_engine() -> Iterator[Engine]:
    engine = create_engine(
        get_postgres_test_database_url(),
        pool_pre_ping=True,
        hide_parameters=True,
    )
    try:
        with engine.connect() as connection:
            current_database = connection.scalar(text("SELECT current_database()"))
            if current_database != POSTGRES_TEST_DATABASE:
                raise RuntimeError(
                    "PostgreSQL integration tests connected to an unexpected "
                    "database."
                )
        yield engine
    finally:
        engine.dispose()
