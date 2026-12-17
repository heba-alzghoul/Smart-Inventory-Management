from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import sklearn
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.security as security
import app.services.forecasting as forecasting_service
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.ml.forecasting import FORECAST_FEATURES
from app.models import Category, InventoryMovement, Product, User, UserRole
from app.schemas.forecasts import ForecastResponse
from app.services.forecasting import ForecastModelState
from app.api.v1.routes.forecasts import get_forecast_model_state


TEST_PASSWORD = "A-valid-test-password-2026"
TEST_SIGNING_SECRET = "test-only-signing-key-with-at-least-32-characters"
AS_OF = datetime.now(UTC).date()


class FakeForecastModel:
    feature_names_in_ = np.asarray(FORECAST_FEATURES, dtype=object)
    n_features_in_ = len(FORECAST_FEATURES)
    n_outputs_ = 7

    def __init__(self, predictions: list[float] | None = None) -> None:
        self.predictions = predictions or [1, 2, 3, 4, 5, 6, 7]
        self.received_features: list[Any] = []

    def predict(self, features: Any) -> np.ndarray:
        self.received_features.append(features.copy())
        return np.tile(np.asarray(self.predictions, dtype=float), (len(features), 1))


def forecast_model_state(
    model: FakeForecastModel | None = None,
    *,
    stock_codes: frozenset[str] = frozenset({"10002"}),
) -> ForecastModelState:
    return ForecastModelState(
        model=model or FakeForecastModel(),
        metadata={
            "model_name": "RandomForestRegressor-direct-multioutput-7d",
            "model_version": "test",
            "source_data_start": "2009-12-15",
            "source_data_end": "2011-12-08",
            "training_window_start": "2009-12-15",
            "training_window_end": "2011-07-09",
        },
        stock_codes=stock_codes,
    )


@pytest.fixture
def api(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker[Session], User, Category]]:
    settings = Settings(
        jwt_secret_key=SecretStr(TEST_SIGNING_SECRET),
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
    )
    monkeypatch.setattr(security, "get_settings", lambda: settings)

    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    with test_sessions.begin() as session:
        category = Category(name="Forecast category")
        manager = User(
            full_name="Forecast Manager",
            username="forecast-manager",
            email="forecast-manager@example.com",
            hashed_password=security.hash_password(TEST_PASSWORD),
            role=UserRole.INVENTORY_MANAGER,
        )
        session.add_all([category, manager])
        session.flush()

    def override_get_db() -> Iterator[Session]:
        with test_sessions() as session:
            yield session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_forecast_model_state] = (
        lambda: forecast_model_state()
    )
    try:
        with TestClient(app) as client:
            yield client, test_sessions, manager, category
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        engine.dispose()


def authorization_header(user: User) -> dict[str, str]:
    token, _ = security.create_access_token(user.id, user.role)
    return {"Authorization": f"Bearer {token}"}


def create_product(
    sessions: sessionmaker[Session],
    category: Category,
    *,
    sku: str = "10002",
    created_days_ago: int = 120,
) -> Product:
    with sessions.begin() as session:
        product = Product(
            name=f"Forecast {sku}",
            sku=sku,
            legacy_category=category.name,
            category_id=category.id,
            cost_price=Decimal("1.00"),
            selling_price=Decimal("2.00"),
            quantity_on_hand=100,
            created_at=datetime.combine(
                AS_OF - timedelta(days=created_days_ago),
                time.min,
                tzinfo=UTC,
            ),
        )
        session.add(product)
        session.flush()
        session.expunge(product)
        return product


def add_outflow_history(
    sessions: sessionmaker[Session],
    product_id: int,
    actor_id: int,
    *,
    start_date: date,
    quantities: list[int],
) -> None:
    with sessions.begin() as session:
        for day_index, quantity in enumerate(quantities):
            if quantity == 0:
                continue
            movement_date = start_date + timedelta(days=day_index)
            session.add(
                InventoryMovement(
                    product_id=product_id,
                    user_id=actor_id,
                    movement_type="OUT",
                    quantity=quantity,
                    created_at=datetime.combine(movement_date, time(12)),
                )
            )


def test_forecast_returns_exactly_seven_daily_predictions_and_total(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category)
    add_outflow_history(
        sessions,
        product.id,
        manager.id,
        start_date=AS_OF - timedelta(days=90),
        quantities=[1] * 76 + list(range(1, 15)),
    )
    fake_model = FakeForecastModel()
    app.dependency_overrides[get_forecast_model_state] = lambda: (
        forecast_model_state(fake_model)
    )

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(manager),
    )

    assert response.status_code == 200
    result = response.json()
    parsed = ForecastResponse.model_validate(result)
    assert parsed.product_id == product.id
    assert parsed.sku == "10002"
    assert parsed.product_name == f"Forecast {product.sku}"
    assert parsed.horizon_days == 7
    assert len(parsed.daily_predictions) == 7
    assert [item.date for item in parsed.daily_predictions] == [
        AS_OF + timedelta(days=step)
        for step in range(1, 8)
    ]
    assert [item.predicted_demand for item in parsed.daily_predictions] == [
        1, 2, 3, 4, 5, 6, 7
    ]
    assert parsed.total_predicted_demand == 28
    assert parsed.source_data_window.start_date == AS_OF - timedelta(days=90)
    assert parsed.source_data_window.end_date == AS_OF - timedelta(days=1)
    assert parsed.model_name == "RandomForestRegressor-direct-multioutput-7d"
    assert parsed.forecast_generated_at.tzinfo is not None

    features = fake_model.received_features[0].iloc[0]
    assert features["Lag_1"] == 14
    assert features["Lag_7"] == 8
    assert features["Lag_14"] == 1
    assert features["Rolling_Mean_7"] == 11
    assert features["Rolling_Mean_14"] == 7.5


def test_forecast_total_endpoint_returns_the_seven_day_sum(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category)
    add_outflow_history(
        sessions,
        product.id,
        manager.id,
        start_date=AS_OF - timedelta(days=90),
        quantities=[2] * 90,
    )

    response = client.get(
        f"/api/v1/forecasts/{product.id}/total",
        headers=authorization_header(manager),
    )

    assert response.status_code == 200
    assert response.json()["total_predicted_demand"] == 28
    assert response.json()["horizon_days"] == 7


def test_forecast_rejects_non_seven_day_horizons(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category)

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        params={"horizon_days": 8},
        headers=authorization_header(manager),
    )

    assert response.status_code == 422


def test_unmatched_sku_returns_forecast_unavailable(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category, sku="UNMAPPED")

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(manager),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FORECAST_UNAVAILABLE"
    assert "exact StockCode match" in response.json()["error"]["message"]


def test_insufficient_product_history_returns_typed_error(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(
        sessions,
        category,
        created_days_ago=30,
    )

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(manager),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INSUFFICIENT_DATA"


def test_missing_model_artifact_is_reported_without_api_startup_failure(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
    tmp_path: Path,
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category)
    missing_state = forecasting_service.load_forecast_model(
        tmp_path / "missing.joblib"
    )
    app.dependency_overrides[get_forecast_model_state] = lambda: missing_state

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(manager),
    )

    assert missing_state.model is None
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "FORECAST_UNAVAILABLE"


def test_forecast_predictions_are_never_negative(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category)
    add_outflow_history(
        sessions,
        product.id,
        manager.id,
        start_date=AS_OF - timedelta(days=90),
        quantities=[1] * 90,
    )
    fake_model = FakeForecastModel([-1, -2, -3, -4, -5, -6, -7])
    app.dependency_overrides[get_forecast_model_state] = lambda: (
        forecast_model_state(fake_model)
    )

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(manager),
    )

    assert response.status_code == 200
    assert response.json()["total_predicted_demand"] == 0
    assert all(
        item["predicted_demand"] >= 0
        for item in response.json()["daily_predictions"]
    )


def test_forecasts_require_manager_or_admin_permissions(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, _, category = api
    employee = User(
        full_name="Forecast Employee",
        username="forecast-employee",
        email="forecast-employee@example.com",
        hashed_password=security.hash_password(TEST_PASSWORD),
        role=UserRole.EMPLOYEE,
    )
    with sessions.begin() as session:
        session.add(employee)
        session.flush()
        session.expunge(employee)
    product = create_product(sessions, category)

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(employee),
    )

    assert response.status_code == 403
    assert client.get(f"/api/v1/forecasts/{product.id}").status_code == 401


def test_batch_forecasts_return_per_product_availability(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    mapped = create_product(sessions, category)
    unmatched = create_product(sessions, category, sku="OTHER")
    add_outflow_history(
        sessions,
        mapped.id,
        manager.id,
        start_date=AS_OF - timedelta(days=90),
        quantities=[1] * 90,
    )

    response = client.post(
        "/api/v1/forecasts/batch",
        json={"product_ids": [mapped.id, unmatched.id, 999999]},
        headers=authorization_header(manager),
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["status"] for item in items] == [
        "available",
        "unavailable",
        "unavailable",
    ]
    assert items[0]["forecast"]["horizon_days"] == 7
    assert items[1]["error"]["code"] == "FORECAST_UNAVAILABLE"
    assert items[2]["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_intermittent_demand_is_not_given_an_unvalidated_forecast(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, sessions, manager, category = api
    product = create_product(sessions, category)
    add_outflow_history(
        sessions,
        product.id,
        manager.id,
        start_date=AS_OF - timedelta(days=90),
        quantities=[1] * 18 + [0] * 72,
    )

    response = client.get(
        f"/api/v1/forecasts/{product.id}",
        headers=authorization_header(manager),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FORECAST_UNAVAILABLE"
    assert "intermittent demand" in response.json()["error"]["message"]


def test_model_loading_is_cached_and_schema_checked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "valid.joblib"
    model_path.write_bytes(b"test artifact")
    metadata = {
        "schema_version": 1,
        "method": "direct_multioutput",
        "horizon_days": 7,
        "model_type": "sklearn.ensemble.RandomForestRegressor",
        "sklearn_version": sklearn.__version__,
        "feature_names": list(FORECAST_FEATURES),
        "stock_codes": ["10002"],
        "source_data_start": "2009-12-15",
        "source_data_end": "2011-12-08",
        "training_window_start": "2009-12-15",
        "training_window_end": "2011-07-09",
    }
    model_path.with_suffix(".json").write_text(
        __import__("json").dumps(metadata),
        encoding="utf-8",
    )
    fake_model = FakeForecastModel()
    calls = 0

    def fake_load(path: Path) -> FakeForecastModel:
        nonlocal calls
        calls += 1
        return fake_model

    monkeypatch.setattr(forecasting_service.joblib, "load", fake_load)
    forecasting_service.load_forecast_model.cache_clear()
    try:
        first = forecasting_service.load_forecast_model(model_path)
        second = forecasting_service.load_forecast_model(model_path)
    finally:
        forecasting_service.load_forecast_model.cache_clear()

    assert first is second
    assert first.model is fake_model
    assert first.stock_codes == frozenset({"10002"})
    assert calls == 1


def test_forecast_openapi_documents_all_endpoints(
    api: tuple[TestClient, sessionmaker[Session], User, Category],
) -> None:
    client, _, _, _ = api
    openapi = client.get("/openapi.json").json()

    assert "/api/v1/forecasts/{product_id}" in openapi["paths"]
    assert "/api/v1/forecasts/{product_id}/total" in openapi["paths"]
    assert "/api/v1/forecasts/batch" in openapi["paths"]
