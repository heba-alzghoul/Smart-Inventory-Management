from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.core.errors import api_exception
from app.db.session import get_db
from app.models.user import UserRole
from app.schemas.forecasts import (
    ForecastBatchItem,
    ForecastBatchRequest,
    ForecastBatchResponse,
    ForecastIssueResponse,
    ForecastResponse,
    ForecastTotalResponse,
)
from app.services.forecasting import (
    ForecastIssue,
    ForecastModelState,
    get_product_forecast,
    get_product_forecasts,
)


router = APIRouter(prefix="/forecasts", tags=["forecasts"])
_FORECAST_ROLES = (UserRole.ADMIN, UserRole.INVENTORY_MANAGER)


def get_forecast_model_state(request: Request) -> ForecastModelState:
    return request.app.state.forecast_model_state


def _raise_forecast_issue(
    result: ForecastResponse | ForecastIssue,
) -> ForecastResponse:
    if isinstance(result, ForecastIssue):
        raise api_exception(
            result.status_code,
            result.code,
            result.message,
        )
    return result


@router.get(
    "/{product_id}/total",
    response_model=ForecastTotalResponse,
    summary="Get a product's seven-day total demand forecast",
    dependencies=[Depends(require_roles(*_FORECAST_ROLES))],
    responses={
        404: {"description": "Product was not found."},
        422: {"description": "SKU mapping or history is unavailable."},
        503: {"description": "The forecasting model is unavailable."},
    },
)
def get_product_forecast_total(
    product_id: int = Path(ge=1),
    horizon_days: Literal[7] = Query(default=7),
    session: Session = Depends(get_db),
    model_state: ForecastModelState = Depends(get_forecast_model_state),
) -> ForecastTotalResponse:
    del horizon_days
    result = _raise_forecast_issue(
        get_product_forecast(session, product_id, model_state)
    )
    return ForecastTotalResponse(
        product_id=result.product_id,
        sku=result.sku,
        product_name=result.product_name,
        forecast_generated_at=result.forecast_generated_at,
        horizon_days=result.horizon_days,
        total_predicted_demand=result.total_predicted_demand,
        model_name=result.model_name,
        model_version=result.model_version,
        source_data_window=result.source_data_window,
        training_data_window=result.training_data_window,
        limitation_note=result.limitation_note,
    )


@router.get(
    "/{product_id}",
    response_model=ForecastResponse,
    summary="Get a product's seven-day daily demand forecast",
    dependencies=[Depends(require_roles(*_FORECAST_ROLES))],
    responses={
        404: {"description": "Product was not found."},
        422: {"description": "SKU mapping or history is unavailable."},
        503: {"description": "The forecasting model is unavailable."},
    },
)
def get_product_forecast_endpoint(
    product_id: int = Path(ge=1),
    horizon_days: Literal[7] = Query(default=7),
    session: Session = Depends(get_db),
    model_state: ForecastModelState = Depends(get_forecast_model_state),
) -> ForecastResponse:
    del horizon_days
    return _raise_forecast_issue(
        get_product_forecast(session, product_id, model_state)
    )


@router.post(
    "/batch",
    response_model=ForecastBatchResponse,
    summary="Get seven-day forecasts for multiple products",
    dependencies=[Depends(require_roles(*_FORECAST_ROLES))],
    responses={
        422: {"description": "Invalid product ID list."},
    },
)
def get_product_forecasts_endpoint(
    request: ForecastBatchRequest,
    session: Session = Depends(get_db),
    model_state: ForecastModelState = Depends(get_forecast_model_state),
) -> ForecastBatchResponse:
    outcomes = get_product_forecasts(
        session,
        request.product_ids,
        model_state,
    )
    items: list[ForecastBatchItem] = []
    for product_id, outcome in zip(request.product_ids, outcomes, strict=True):
        if isinstance(outcome, ForecastIssue):
            items.append(
                ForecastBatchItem(
                    product_id=product_id,
                    status="unavailable",
                    error=ForecastIssueResponse(
                        code=outcome.code,
                        message=outcome.message,
                    ),
                )
            )
        else:
            items.append(
                ForecastBatchItem(
                    product_id=product_id,
                    status="available",
                    forecast=outcome,
                )
            )
    return ForecastBatchResponse(items=items)
