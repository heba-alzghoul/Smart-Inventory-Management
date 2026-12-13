from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

import app.core.config as config
import app.db.session as database_session


def test_settings_and_bootstrap_engine_load_backend_env_outside_project_cwd(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / "backend" / ".env"
    env_file.parent.mkdir()
    env_file.write_text(
        "\n".join(
            [
                "DATABASE_URL=postgresql+psycopg://test-user:test-password@"
                "localhost:5432/smart_inventory-db",
                "JWT_SECRET_KEY=test-only-secret-with-more-than-32-characters",
                "JWT_ALGORITHM=HS256",
                "ACCESS_TOKEN_EXPIRE_MINUTES=30",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    outside_directory = tmp_path / "outside"
    outside_directory.mkdir()
    monkeypatch.chdir(outside_directory)
    monkeypatch.setattr(config, "BACKEND_ENV_FILE", env_file)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    config.get_settings.cache_clear()
    database_session.get_engine.cache_clear()

    engine = None
    try:
        settings = config.get_settings()
        parsed_url = make_url(settings.database_url)
        engine = database_session.get_engine()
        assert parsed_url.drivername == "postgresql+psycopg"
        assert parsed_url.host == "localhost"
        assert parsed_url.port == 5432
        assert parsed_url.database == "smart_inventory-db"
        assert len(settings.jwt_secret_key.get_secret_value()) >= 32
        assert engine.url.database == "smart_inventory-db"
        with database_session.SessionLocal(bind=engine) as session:
            assert session.get_bind() is engine
    finally:
        if engine is not None:
            engine.dispose()
        database_session.get_engine.cache_clear()
        config.get_settings.cache_clear()
