from datetime import datetime
from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)


class SalesOrderStatus(str, Enum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"


class SalesOrderItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: StrictInt = Field(gt=0)
    quantity: StrictInt = Field(gt=0, le=2_147_483_647)


def _validate_unique_items(
    items: list[SalesOrderItemCreate],
) -> list[SalesOrderItemCreate]:
    product_ids = [item.product_id for item in items]
    if len(product_ids) != len(set(product_ids)):
        raise ValueError("An order cannot contain the same product more than once.")
    return items


class SalesOrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SalesOrderItemCreate] = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("items")
    @classmethod
    def require_unique_products(
        cls,
        items: list[SalesOrderItemCreate],
    ) -> list[SalesOrderItemCreate]:
        return _validate_unique_items(items)


class SalesOrderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SalesOrderItemCreate] | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("items")
    @classmethod
    def require_unique_products(
        cls,
        items: list[SalesOrderItemCreate] | None,
    ) -> list[SalesOrderItemCreate] | None:
        return _validate_unique_items(items) if items is not None else items

    @model_validator(mode="after")
    def validate_patch(self) -> "SalesOrderUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        if "items" in self.model_fields_set and self.items is None:
            raise ValueError("Order items cannot be null.")
        return self


class SalesOrderCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class SalesOrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str = Field(validation_alias="product_name_snapshot")
    product_sku: str = Field(validation_alias="product_sku_snapshot")
    quantity: int


class SalesOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_number: str
    employee_id: int = Field(validation_alias="created_by")
    status: SalesOrderStatus
    note: str | None
    created_at: datetime
    updated_at: datetime
    confirmed_by: int | None
    confirmed_at: datetime | None
    cancelled_by: int | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    total_quantity: int
    items: list[SalesOrderItemResponse]


class SalesOrderPage(BaseModel):
    items: list[SalesOrderResponse]
    page: int
    page_size: int
    total: int


