from pydantic import AliasChoices, BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(
        min_length=1,
        max_length=255,
        validation_alias=AliasChoices("username", "login"),
    )
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_login(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("Username or email is required.")
        return normalized


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
