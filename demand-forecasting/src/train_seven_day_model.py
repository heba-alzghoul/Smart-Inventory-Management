from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "backend"))

from app.ml.forecasting import (  # noqa: E402
    FORECAST_FEATURES,
    FORECAST_HORIZON_DAYS,
)


DATA_PATH = (
    REPOSITORY_ROOT
    / "demand-forecasting"
    / "data"
    / "processed"
    / "daily_demand_features.csv"
)
MODEL_PATH = (
    REPOSITORY_ROOT
    / "demand-forecasting"
    / "models"
    / "random_forest_7d.joblib"
)
METADATA_PATH = MODEL_PATH.with_suffix(".json")
LEGACY_MODEL_PATH = (
    REPOSITORY_ROOT
    / "demand-forecasting"
    / "models"
    / "random_forest_model.pkl"
)

TRAINING_SAMPLE_INTERVAL_DAYS = 7
VALIDATION_ORIGIN_INTERVAL_DAYS = 7
INTERMITTENT_ZERO_SHARE_THRESHOLD = 0.8
INTERMITTENT_PROFILE_WINDOW_DAYS = 90
RANDOM_FOREST_PARAMETERS = {
    "n_estimators": 100,
    "max_depth": 12,
    "min_samples_leaf": 5,
    "random_state": 42,
    "n_jobs": -1,
}


def _metric_values(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | None]:
    actual_flat = actual.reshape(-1)
    predicted_flat = predicted.reshape(-1)
    absolute_error = np.abs(actual_flat - predicted_flat)
    actual_total = float(actual_flat.sum())
    return {
        "mae": float(mean_absolute_error(actual_flat, predicted_flat)),
        "rmse": float(np.sqrt(mean_squared_error(actual_flat, predicted_flat))),
        "wape_percent": (
            float(absolute_error.sum() / actual_total * 100)
            if actual_total > 0
            else None
        ),
    }


def _append_profile_results(
    results: dict[str, dict[str, list[np.ndarray]]],
    profile: str,
    actual: np.ndarray,
    predictions: dict[str, np.ndarray],
) -> None:
    results[profile]["actual"].append(actual.reshape(-1))
    for model_name, predicted in predictions.items():
        results[profile][model_name].append(predicted.reshape(-1))


def _evaluate(
    frame: pd.DataFrame,
    model: RandomForestRegressor,
    legacy_model: Any,
    split_date: pd.Timestamp,
) -> dict[str, Any]:
    wide = frame.pivot(
        index="Date",
        columns="StockCode",
        values="Daily_Demand",
    ).sort_index(axis=1)
    dates = pd.DatetimeIndex(wide.index)
    daily_values = wide.to_numpy(dtype=np.float32)
    codes = wide.columns
    first_test_origin = int(dates.searchsorted(split_date, side="left"))
    last_test_origin = len(dates) - FORECAST_HORIZON_DAYS
    origins = list(
        range(
            first_test_origin,
            last_test_origin,
            VALIDATION_ORIGIN_INTERVAL_DAYS,
        )
    )
    if not origins:
        raise ValueError("The chronological holdout has no complete 7-day windows.")

    profile_names = ("all", "intermittent", "more_frequent")
    model_names = (
        "direct_random_forest_7d",
        "legacy_random_forest_recursive",
        "last_value",
        "weekly_seasonal",
    )
    results = {
        profile: {
            key: []
            for key in ("actual", *model_names)
        }
        for profile in profile_names
    }
    legacy_features = tuple(legacy_model.feature_names_in_)
    if legacy_features != (
        *FORECAST_FEATURES,
        "Product_Avg_Demand",
    ):
        raise ValueError("The saved one-day Random Forest feature schema changed.")

    for origin_index in origins:
        origin_date = dates[origin_index]
        origin_rows = (
            frame.loc[frame["Date"] == origin_date]
            .set_index("StockCode")
            .reindex(codes)
        )
        actual = np.column_stack(
            [
                daily_values[origin_index + step, :]
                for step in range(1, FORECAST_HORIZON_DAYS + 1)
            ]
        )
        direct_prediction = np.maximum(
            model.predict(origin_rows.loc[:, list(FORECAST_FEATURES)]),
            0,
        )
        last_value = np.repeat(
            daily_values[origin_index, :, np.newaxis],
            FORECAST_HORIZON_DAYS,
            axis=1,
        )
        seasonal = np.column_stack(
            [
                daily_values[origin_index + step - 7, :]
                for step in range(1, FORECAST_HORIZON_DAYS + 1)
            ]
        )

        recursive_values = daily_values.copy()
        for step in range(1, FORECAST_HORIZON_DAYS + 1):
            row_index = origin_index + step - 1
            row_date = dates[row_index]
            available_history = recursive_values[: row_index + 1, :]
            features = pd.DataFrame(
                {
                    "Lag_1": recursive_values[row_index - 1, :],
                    "Lag_7": recursive_values[row_index - 7, :],
                    "Lag_14": recursive_values[row_index - 14, :],
                    "Rolling_Mean_7": recursive_values[
                        row_index - 7 : row_index, :
                    ].mean(axis=0),
                    "Rolling_Mean_14": recursive_values[
                        row_index - 14 : row_index, :
                    ].mean(axis=0),
                    "Day_of_Week": np.full(
                        len(codes),
                        row_date.day_of_week,
                    ),
                    "Month": np.full(len(codes), row_date.month),
                    "Is_Weekend": np.full(
                        len(codes),
                        int(row_date.day_of_week >= 5),
                    ),
                    "Product_Avg_Demand": available_history.mean(axis=0),
                },
                columns=legacy_features,
            )
            recursive_values[row_index + 1, :] = np.maximum(
                legacy_model.predict(features),
                0,
            )
        recursive_prediction = recursive_values[
            origin_index + 1 : origin_index + FORECAST_HORIZON_DAYS + 1,
            :,
        ].T

        predictions = {
            "direct_random_forest_7d": direct_prediction,
            "legacy_random_forest_recursive": recursive_prediction,
            "last_value": last_value,
            "weekly_seasonal": seasonal,
        }
        _append_profile_results(results, "all", actual, predictions)

        profile_history = daily_values[
            max(0, origin_index - INTERMITTENT_PROFILE_WINDOW_DAYS + 1) :
            origin_index + 1,
            :,
        ]
        intermittent = (
            (profile_history == 0).mean(axis=0)
            >= INTERMITTENT_ZERO_SHARE_THRESHOLD
        )
        for profile, mask in (
            ("intermittent", intermittent),
            ("more_frequent", ~intermittent),
        ):
            if mask.any():
                _append_profile_results(
                    results,
                    profile,
                    actual[mask, :],
                    {name: values[mask, :] for name, values in predictions.items()},
                )

    evaluation: dict[str, Any] = {
        "chronological_split_date": split_date.date().isoformat(),
        "validation_origin_interval_days": VALIDATION_ORIGIN_INTERVAL_DAYS,
        "validation_origin_count": len(origins),
        "validation_origin_start": dates[origins[0]].date().isoformat(),
        "validation_origin_end": dates[origins[-1]].date().isoformat(),
        "metrics": {},
        "demand_profiles": {
            "definition": (
                "intermittent means at least 80% zero-demand days in the "
                "90 calendar days before each forecast origin"
            ),
            "metrics": {},
        },
    }
    for model_name in model_names:
        actual_all = np.concatenate(results["all"]["actual"])
        predicted_all = np.concatenate(results["all"][model_name])
        evaluation["metrics"][model_name] = _metric_values(
            actual_all,
            predicted_all,
        )
        evaluation["demand_profiles"]["metrics"][model_name] = {}
        for profile in ("intermittent", "more_frequent"):
            profile_actual = results[profile]["actual"]
            if not profile_actual:
                evaluation["demand_profiles"]["metrics"][model_name][profile] = None
                continue
            evaluation["demand_profiles"]["metrics"][model_name][profile] = (
                _metric_values(
                    np.concatenate(profile_actual),
                    np.concatenate(results[profile][model_name]),
                )
            )
    evaluation["validation_observations"] = len(actual_all)
    return evaluation


def train_and_save() -> None:
    if not DATA_PATH.is_file() or not LEGACY_MODEL_PATH.is_file():
        raise FileNotFoundError(
            "The prepared demand dataset and existing Random Forest baseline "
            "are both required."
        )
    frame = pd.read_csv(
        DATA_PATH,
        dtype={"StockCode": "string", "Daily_Demand": "float32"},
        parse_dates=["Date"],
        usecols=[
            "StockCode",
            "Date",
            "Daily_Demand",
            *FORECAST_FEATURES,
        ],
    ).sort_values(["StockCode", "Date"], ignore_index=True)

    grouped_demand = frame.groupby("StockCode", sort=False)["Daily_Demand"]
    target_matrix = np.column_stack(
        [
            grouped_demand.shift(-step).to_numpy(dtype=np.float32)
            for step in range(1, FORECAST_HORIZON_DAYS + 1)
        ]
    )
    valid_targets = np.isfinite(target_matrix).all(axis=1)
    split_date = pd.Timestamp(frame["Date"].quantile(0.8)).normalize()
    training_end = split_date - pd.Timedelta(days=FORECAST_HORIZON_DAYS)
    product_codes = frame["StockCode"].astype("category")
    product_group_ids = product_codes.cat.codes.to_numpy()
    product_day_positions = (
        frame.groupby("StockCode", sort=False).cumcount().to_numpy()
    )
    sampled_origins = (
        (product_group_ids + product_day_positions)
        % TRAINING_SAMPLE_INTERVAL_DAYS
        == 0
    )
    training_rows = (
        (frame["Date"].to_numpy() < training_end.to_datetime64())
        & valid_targets
        & sampled_origins
    )
    if not training_rows.any():
        raise ValueError("No valid training windows were produced.")

    model = RandomForestRegressor(**RANDOM_FOREST_PARAMETERS)
    model.fit(
        frame.loc[training_rows, list(FORECAST_FEATURES)],
        target_matrix[training_rows],
    )
    legacy_model = joblib.load(LEGACY_MODEL_PATH)
    evaluation = _evaluate(frame, model, legacy_model, split_date)

    metadata = {
        "schema_version": 1,
        "model_name": "RandomForestRegressor-direct-multioutput-7d",
        "model_version": "1",
        "model_type": "sklearn.ensemble.RandomForestRegressor",
        "method": "direct_multioutput",
        "horizon_days": FORECAST_HORIZON_DAYS,
        "target_unit": "units_per_day",
        "feature_names": list(FORECAST_FEATURES),
        "random_forest_parameters": RANDOM_FOREST_PARAMETERS,
        "training_sample_interval_days": TRAINING_SAMPLE_INTERVAL_DAYS,
        "training_window_start": frame["Date"].min().date().isoformat(),
        "training_window_end": frame.loc[training_rows, "Date"]
        .max()
        .date()
        .isoformat(),
        "source_data_start": frame["Date"].min().date().isoformat(),
        "source_data_end": frame["Date"].max().date().isoformat(),
        "training_row_count": int(training_rows.sum()),
        "stock_codes": sorted(frame["StockCode"].unique().tolist()),
        "sklearn_version": sklearn.__version__,
        "evaluation": evaluation,
    }
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_PATH, compress=3)
    METADATA_PATH.write_text(
        json.dumps(metadata, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(json.dumps(metadata["evaluation"], indent=2, sort_keys=True))
    print(f"Model saved to {MODEL_PATH.relative_to(REPOSITORY_ROOT)}")
    print(f"Metadata saved to {METADATA_PATH.relative_to(REPOSITORY_ROOT)}")


if __name__ == "__main__":
    train_and_save()
