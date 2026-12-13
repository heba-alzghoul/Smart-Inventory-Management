from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def create_db_engine(database_url: str | None = None) -> Engine:
    url = get_settings().database_url if database_url is None else database_url
    if not url.strip() or "<user>" in url or "<password>" in url:
        raise RuntimeError(
            "DATABASE_URL is not configured with usable credentials."
        )

    try:
        parsed_url = make_url(url)
    except ArgumentError:
        raise RuntimeError("DATABASE_URL is invalid.") from None

    if parsed_url.drivername != "postgresql+psycopg":
        raise RuntimeError(
            "DATABASE_URL must use PostgreSQL with the psycopg driver."
        )

    return create_engine(
        parsed_url,
        pool_pre_ping=True,
        echo=False,
        hide_parameters=True,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_db_engine()


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal(bind=get_engine()) as session:
        yield session

