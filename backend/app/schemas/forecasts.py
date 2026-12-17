from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator


SevenDays = Literal[7]
ProductId = Annotated[int, Field(gt=0)]


class DailyDemandPrediction(BaseModel):
    date: date
    predicted_demand: float = Field(ge=0, allow_inf_nan=False)


class ForecastDataWindow(BaseModel):
    start_date: date
    end_date: date


class ForecastResponse(BaseModel):
    product_id: int
    sku: str
    product_name: str
    forecast_generated_at: AwareDatetime
    horizon_days: SevenDays
    daily_predictions: list[DailyDemandPrediction] = Field(
        min_length=7,
        max_length=7,
    )
    total_predicted_demand: float = Field(ge=0, allow_inf_nan=False)
    model_name: str
    model_version: str
    source_data_window: ForecastDataWindow
    training_data_window: ForecastDataWindow
    limitation_note: str


class ForecastTotalResponse(BaseModel):
    product_id: int
    sku: str
    product_name: str
    forecast_generated_at: AwareDatetime
    horizon_days: SevenDays
    total_predicted_demand: float = Field(ge=0, allow_inf_nan=False)
    model_name: str
    model_version: str
    source_data_window: ForecastDataWindow
    training_data_window: ForecastDataWindow
    limitation_note: str


class ForecastBatchRequest(BaseModel):
    product_ids: list[ProductId] = Field(min_length=1, max_length=100)

    @field_validator("product_ids")
    @classmethod
    def require_unique_product_ids(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("Product IDs must be unique.")
        return value


class ForecastIssueResponse(BaseModel):
    code: str
    message: str


class ForecastBatchItem(BaseModel):
    product_id: int
    status: Literal["available", "unavailable"]
    forecast: ForecastResponse | None = None
    error: ForecastIssueResponse | None = None


class ForecastBatchResponse(BaseModel):
    items: list[ForecastBatchItem]
