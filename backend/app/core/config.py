from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = ""
    jwt_secret_key: str = "replace-with-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1)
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

    def validate_runtime_config(self) -> None:
        if self.app_env.lower() in {"production", "prod"}:
            if "replace-with" in self.jwt_secret_key:
                raise RuntimeError(
                    "JWT_SECRET_KEY must be replaced outside development."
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
    settings = Settings()
    settings.validate_runtime_config()
    return settings
