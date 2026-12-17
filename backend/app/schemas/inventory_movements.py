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


class MovementType(str, Enum):
    IN = "IN"
    OUT = "OUT"
    ADJUSTMENT = "ADJUSTMENT"
    RETURN = "RETURN"
    ADJUSTMENT_IN = "ADJUSTMENT_IN"
    ADJUSTMENT_OUT = "ADJUSTMENT_OUT"


class AdjustmentDirection(str, Enum):
    INCREASE = "INCREASE"
    DECREASE = "DECREASE"


class MovementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    movement_type: MovementOperation
    quantity: int = Field(gt=0, le=2_147_483_647)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class StockAdjustmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0, strict=True)
    direction: AdjustmentDirection
    quantity: int = Field(gt=0, le=2_147_483_647, strict=True)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class CustomerReturnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0, strict=True)
    quantity: int = Field(gt=0, le=2_147_483_647, strict=True)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class MovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    movement_type: MovementType
    quantity: int
    quantity_before: int | None
    quantity_after: int | None
    quantity_delta: int | None
    employee_id: int | None = Field(validation_alias="user_id")
    reason: str | None = Field(validation_alias="notes")
    created_at: datetime | None
    notes: str | None
    reference_type: str | None
    reference_id: int | None
    sales_order_id: int | None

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
