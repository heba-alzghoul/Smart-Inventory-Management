from datetime import date
from typing import Protocol

import numpy as np
import pandas as pd


FORECAST_HORIZON_DAYS = 7
MINIMUM_HISTORY_DAYS = 14
DEMAND_PROFILE_WINDOW_DAYS = 90
FORECAST_FEATURES = (
    "Lag_1",
    "Lag_7",
    "Lag_14",
    "Rolling_Mean_7",
    "Rolling_Mean_14",
    "Day_of_Week",
    "Month",
    "Is_Weekend",
)


class MultiOutputRegressor(Protocol):
    feature_names_in_: np.ndarray
    n_features_in_: int

    def predict(self, features: pd.DataFrame) -> np.ndarray: ...


def build_forecast_features(
    daily_history: list[float],
    forecast_date: date,
) -> pd.DataFrame:
    if len(daily_history) < MINIMUM_HISTORY_DAYS:
        raise ValueError("At least 14 historical daily values are required.")

    history = np.asarray(daily_history[-MINIMUM_HISTORY_DAYS:], dtype=np.float64)
    weekday = forecast_date.weekday()
    values = {
        "Lag_1": history[-1],
        "Lag_7": history[-7],
        "Lag_14": history[0],
        "Rolling_Mean_7": float(history[-7:].mean()),
        "Rolling_Mean_14": float(history.mean()),
        "Day_of_Week": weekday,
        "Month": forecast_date.month,
        "Is_Weekend": int(weekday >= 5),
    }
    return pd.DataFrame([values], columns=FORECAST_FEATURES)
