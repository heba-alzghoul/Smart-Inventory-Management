from collections.abc import Generator

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import Base


def create_db_engine() -> Engine:
    settings = get_settings()
    url = settings.database_url
    if "<user>" in url or "<password>" in url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Copy backend/.env.example to "
            "backend/.env and replace the placeholders."
        )

    from sqlalchemy import create_engine

    return create_engine(url, pool_pre_ping=True)


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    engine = create_db_engine()
    with Session(engine) as session:
        yield session

