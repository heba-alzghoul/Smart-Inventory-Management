from __future__ import annotations

import json
import logging
import pickle
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette import status

from app.ml.forecasting import (
    FORECAST_FEATURES,
    FORECAST_HORIZON_DAYS,
    DEMAND_PROFILE_WINDOW_DAYS,
    MINIMUM_HISTORY_DAYS,
    MultiOutputRegressor,
    build_forecast_features,
)
from app.models.inventory_movement import InventoryMovement
from app.models.product import Product
from app.schemas.forecasts import (
    DailyDemandPrediction,
    ForecastDataWindow,
    ForecastResponse,
)


logger = logging.getLogger(__name__)
MODEL_UNAVAILABLE_MESSAGE = (
    "Seven-day forecasting is unavailable because the configured model "
    "artifact is missing or incompatible."
)
FORECAST_LIMITATION_NOTE = (
    "Demand is derived from recorded OUT inventory movements, which may include "
    "non-customer issues, and stockouts may hide unmet demand. The Random "
    "Forest was trained on Online Retail II data from 2009-2011; estimates are "
    "advisory and depend on exact SKU mapping and recent movement history."
)


@dataclass(frozen=True)
class ForecastModelState:
    model: MultiOutputRegressor | None
    metadata: dict[str, Any] | None
    stock_codes: frozenset[str]
    unavailable_message: str | None = None


@dataclass(frozen=True)
class ForecastIssue:
    status_code: int
    code: str
    message: str


def _unavailable_state(error: Exception | None = None) -> ForecastModelState:
    if error is None:
        logger.error("Seven-day forecasting artifact or metadata is unavailable.")
    else:
        logger.error(
            "Seven-day forecasting artifact could not be loaded (%s).",
            type(error).__name__,
        )
    return ForecastModelState(
        model=None,
        metadata=None,
        stock_codes=frozenset(),
        unavailable_message=MODEL_UNAVAILABLE_MESSAGE,
    )


@lru_cache(maxsize=4)
def load_forecast_model(model_path: Path) -> ForecastModelState:
    model_path = model_path.expanduser().resolve()
    metadata_path = model_path.with_suffix(".json")
    if not model_path.is_file() or not metadata_path.is_file():
        return _unavailable_state()

    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        model = joblib.load(model_path)
    except (
        OSError,
        EOFError,
        ImportError,
        AttributeError,
        ValueError,
        TypeError,
        KeyError,
        pickle.UnpicklingError,
    ) as error:
        return _unavailable_state(error)

    try:
        feature_names = tuple(metadata["feature_names"])
        stock_codes = metadata["stock_codes"]
        valid_metadata = (
            metadata["schema_version"] == 1
            and metadata["method"] == "direct_multioutput"
            and metadata["horizon_days"] == FORECAST_HORIZON_DAYS
            and metadata["model_type"]
            == "sklearn.ensemble.RandomForestRegressor"
            and metadata["sklearn_version"] == sklearn.__version__
            and feature_names == FORECAST_FEATURES
            and tuple(model.feature_names_in_) == FORECAST_FEATURES
            and model.n_features_in_ == len(FORECAST_FEATURES)
            and model.n_outputs_ == FORECAST_HORIZON_DAYS
            and callable(model.predict)
            and isinstance(stock_codes, list)
            and bool(stock_codes)
            and all(isinstance(code, str) and code for code in stock_codes)
            and isinstance(metadata["source_data_start"], str)
            and isinstance(metadata["source_data_end"], str)
            and isinstance(metadata["training_window_start"], str)
            and isinstance(metadata["training_window_end"], str)
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        valid_metadata = False

    if not valid_metadata:
        return _unavailable_state(
            ValueError("Forecast model metadata or feature schema did not match.")
        )

    return ForecastModelState(
        model=model,
        metadata=metadata,
        stock_codes=frozenset(stock_codes),
    )


def _issue(
    status_code: int,
    code: str,
    message: str,
) -> ForecastIssue:
    return ForecastIssue(status_code, code, message)


def _history_start(as_of: date) -> date:
    return as_of - timedelta(days=DEMAND_PROFILE_WINDOW_DAYS)


def _to_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError("A movement date was not returned as a valid date.")


def _eligibility_issue(
    product: Product,
    model_state: ForecastModelState,
    history_start: date,
) -> ForecastIssue | None:
    if model_state.model is None or model_state.metadata is None:
        return _issue(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "FORECAST_UNAVAILABLE",
            model_state.unavailable_message or MODEL_UNAVAILABLE_MESSAGE,
        )
    if product.sku not in model_state.stock_codes:
        return _issue(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "FORECAST_UNAVAILABLE",
            "The product SKU has no exact StockCode match in the verified "
            "training data.",
        )
    if product.created_at is None or product.created_at.date() > history_start:
        return _issue(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INSUFFICIENT_DATA",
            "At least 90 complete calendar days of product history are required.",
        )
    return None


def _make_forecast(
    product: Product,
    model_state: ForecastModelState,
    daily_demand: dict[date, float],
    *,
    as_of: date,
    generated_at: datetime,
) -> ForecastResponse | ForecastIssue:
    history_start = _history_start(as_of)
    issue = _eligibility_issue(product, model_state, history_start)
    if issue is not None:
        return issue

    history = [
        daily_demand.get(history_start + timedelta(days=day_index), 0.0)
        for day_index in range(DEMAND_PROFILE_WINDOW_DAYS)
    ]
    zero_share = sum(value == 0 for value in history) / len(history)
    if zero_share >= 0.8:
        return _issue(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "FORECAST_UNAVAILABLE",
            "The validated model did not outperform the last-value baseline "
            "for intermittent demand; no forecast was issued.",
        )
    features = build_forecast_features(
        history[-MINIMUM_HISTORY_DAYS:],
        as_of,
    )
    try:
        prediction = np.asarray(model_state.model.predict(features), dtype=float)
    except (ValueError, TypeError, AttributeError):
        logger.error("Seven-day forecast inference failed for a loaded model.")
        return _issue(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "FORECAST_UNAVAILABLE",
            MODEL_UNAVAILABLE_MESSAGE,
        )

    if prediction.shape != (1, FORECAST_HORIZON_DAYS):
        logger.error("Seven-day forecast model returned an invalid output shape.")
        return _issue(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "FORECAST_UNAVAILABLE",
            MODEL_UNAVAILABLE_MESSAGE,
        )
    values = prediction[0]
    if not np.isfinite(values).all():
        logger.error("Seven-day forecast model returned non-finite predictions.")
        return _issue(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "FORECAST_UNAVAILABLE",
            MODEL_UNAVAILABLE_MESSAGE,
        )
    values = np.maximum(values, 0)

    metadata = model_state.metadata
    assert metadata is not None
    source_end = as_of - timedelta(days=1)
    daily_predictions = [
        DailyDemandPrediction(
            date=as_of + timedelta(days=step),
            predicted_demand=float(values[step - 1]),
        )
        for step in range(1, FORECAST_HORIZON_DAYS + 1)
    ]
    return ForecastResponse(
        product_id=product.id,
        sku=product.sku,
        product_name=product.name,
        forecast_generated_at=generated_at,
        horizon_days=FORECAST_HORIZON_DAYS,
        daily_predictions=daily_predictions,
        total_predicted_demand=float(values.sum()),
        model_name=metadata["model_name"],
        model_version=metadata["model_version"],
        source_data_window=ForecastDataWindow(
            start_date=history_start,
            end_date=source_end,
        ),
        training_data_window=ForecastDataWindow(
            start_date=date.fromisoformat(metadata["training_window_start"]),
            end_date=date.fromisoformat(metadata["training_window_end"]),
        ),
        limitation_note=FORECAST_LIMITATION_NOTE,
    )


def _load_daily_outflows(
    session: Session,
    product_ids: list[int],
    history_start: date,
    as_of: date,
) -> dict[int, dict[date, float]]:
    if not product_ids:
        return {}
    movement_date = func.date(InventoryMovement.created_at)
    rows = session.execute(
        select(
            InventoryMovement.product_id,
            movement_date.label("movement_date"),
            func.sum(InventoryMovement.quantity).label("daily_quantity"),
        )
        .where(
            InventoryMovement.product_id.in_(product_ids),
            InventoryMovement.movement_type == "OUT",
            InventoryMovement.created_at >= history_start,
            InventoryMovement.created_at < as_of,
        )
        .group_by(InventoryMovement.product_id, movement_date)
    ).all()
    result: dict[int, dict[date, float]] = {}
    for product_id, movement_day, daily_quantity in rows:
        result.setdefault(product_id, {})[_to_date(movement_day)] = float(
            daily_quantity
        )
    return result


def get_product_forecast(
    session: Session,
    product_id: int,
    model_state: ForecastModelState,
    *,
    as_of: date | None = None,
    generated_at: datetime | None = None,
) -> ForecastResponse | ForecastIssue:
    forecast_date = as_of or datetime.now(UTC).date()
    generation_time = generated_at or datetime.now(UTC)
    product = session.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.is_active.is_(True),
        )
    )
    if product is None:
        return _issue(
            status.HTTP_404_NOT_FOUND,
            "PRODUCT_NOT_FOUND",
            "The requested active product was not found.",
        )
    history_start = _history_start(forecast_date)
    eligibility = _eligibility_issue(product, model_state, history_start)
    if eligibility is not None:
        return eligibility
    outflows = _load_daily_outflows(
        session,
        [product.id],
        history_start,
        forecast_date,
    )
    return _make_forecast(
        product,
        model_state,
        outflows.get(product.id, {}),
        as_of=forecast_date,
        generated_at=generation_time,
    )


def get_product_forecasts(
    session: Session,
    product_ids: list[int],
    model_state: ForecastModelState,
    *,
    as_of: date | None = None,
    generated_at: datetime | None = None,
) -> list[ForecastResponse | ForecastIssue]:
    forecast_date = as_of or datetime.now(UTC).date()
    generation_time = generated_at or datetime.now(UTC)
    products = session.scalars(
        select(Product).where(
            Product.id.in_(product_ids),
            Product.is_active.is_(True),
        )
    ).all()
    products_by_id = {product.id: product for product in products}
    history_start = _history_start(forecast_date)
    eligible_products: list[Product] = []
    issues: dict[int, ForecastIssue] = {}
    for product_id in product_ids:
        product = products_by_id.get(product_id)
        if product is None:
            issues[product_id] = _issue(
                status.HTTP_404_NOT_FOUND,
                "PRODUCT_NOT_FOUND",
                "The requested active product was not found.",
            )
            continue
        eligibility = _eligibility_issue(product, model_state, history_start)
        if eligibility is not None:
            issues[product_id] = eligibility
        else:
            eligible_products.append(product)

    outflows_by_product = _load_daily_outflows(
        session,
        [product.id for product in eligible_products],
        history_start,
        forecast_date,
    )
    outcomes: list[ForecastResponse | ForecastIssue] = []
    for product_id in product_ids:
        if product_id in issues:
            outcomes.append(issues[product_id])
            continue
        product = products_by_id[product_id]
        outcomes.append(
            _make_forecast(
                product,
                model_state,
                outflows_by_product.get(product_id, {}),
                as_of=forecast_date,
                generated_at=generation_time,
            )
        )
    return outcomes
