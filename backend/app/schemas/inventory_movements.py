from datetime import UTC, datetime
from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class MovementOperation(str, Enum):
    IN = "IN"
    OUT = "OUT"


class MovementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    movement_type: MovementOperation
    quantity: int = Field(gt=0, le=2_147_483_647)
    notes: str | None = None


class MovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    movement_type: str
    quantity: int
    employee_id: int | None = Field(validation_alias="user_id")
    created_at: datetime | None
    notes: str | None

    @field_validator("created_at", mode="before")
    @classmethod
    def interpret_legacy_naive_timestamp_as_utc(
        cls,
        value: object,
    ) -> object:
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class MovementPage(BaseModel):
    items: list[MovementResponse]
    page: int
    page_size: int
    total: int
