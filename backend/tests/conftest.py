from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.db.incremental_migration import LATEST_REVISION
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
            current_database, current_schema, effective_schemas = connection.execute(
                text("SELECT current_database(), current_schema(), current_schemas(false)")
            ).one()
            if current_database != POSTGRES_TEST_DATABASE:
                raise RuntimeError(
                    "PostgreSQL integration tests connected to an unexpected "
                    "database."
                )
            if current_schema != "public" or effective_schemas != ["public"]:
                raise RuntimeError(
                    "PostgreSQL integration tests require public as the only "
                    "effective schema."
                )
            revisions = connection.execute(
                text("SELECT version_num FROM public.alembic_version")
            ).scalars().all()
            if revisions != [LATEST_REVISION]:
                raise RuntimeError(
                    "PostgreSQL integration tests require Alembic revision "
                    f"{LATEST_REVISION}."
                )
        yield engine
    finally:
        engine.dispose()
