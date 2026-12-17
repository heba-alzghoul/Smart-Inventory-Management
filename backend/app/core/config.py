from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = ""
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1)
    forecast_model_path: Path = (
        Path(__file__).resolve().parents[3]
        / "demand-forecasting"
        / "models"
        / "random_forest_7d.joblib"
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:5173",
        ]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        if value not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be a supported HMAC algorithm.")
        return value

    def validate_runtime_config(self) -> None:
        if self.app_env.lower() in {"production", "prod"}:
            secret = self.jwt_secret_key.get_secret_value()
            if len(secret) < 32 or "replace-with" in secret:
                raise RuntimeError(
                    "JWT_SECRET_KEY must be at least 32 characters and configured "
                    "outside development."
                )
            if (
                not self.database_url.strip()
                or "<user>" in self.database_url
                or "<password>" in self.database_url
            ):
                raise RuntimeError(
                    "DATABASE_URL must be configured without placeholders "
                    "outside development."
                )


@lru_cache
def get_settings() -> Settings:
    settings = Settings(_env_file=BACKEND_ENV_FILE)
    settings.validate_runtime_config()
    return settings
