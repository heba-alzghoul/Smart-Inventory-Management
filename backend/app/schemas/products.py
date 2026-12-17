from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


POSTGRES_INTEGER_MAX = 2_147_483_647


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    sku: str = Field(min_length=1, max_length=100)
    description: str | None = None
    category_id: int = Field(gt=0)
    supplier_id: int | None = Field(default=None, gt=0)
    cost_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    selling_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    minimum_stock_level: int = Field(
        default=0,
        ge=0,
        le=POSTGRES_INTEGER_MAX,
    )

    @field_validator("name", "sku", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category_id: int | None = Field(default=None, gt=0)
    supplier_id: int | None = Field(default=None, gt=0)
    cost_price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=2,
    )
    selling_price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=2,
    )
    minimum_stock_level: int | None = Field(
        default=None,
        ge=0,
        le=POSTGRES_INTEGER_MAX,
    )

    @field_validator("name", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_patch_fields(self) -> "ProductUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        if any(
            getattr(self, field) is None
            for field in self.model_fields_set
            if field not in {"description", "supplier_id"}
        ):
            raise ValueError("Required product fields cannot be set to null.")
        return self


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sku: str
    description: str | None
    category_id: int
    category_name: str
    supplier_id: int | None
    supplier_name: str | None
    cost_price: Decimal
    selling_price: Decimal
    quantity_on_hand: int
    minimum_stock_level: int
    qr_token: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductPage(BaseModel):
    items: list[ProductResponse]
    page: int
    page_size: int
    total: int
