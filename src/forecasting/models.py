"""Forecasting models. Each returns non-negative daily forecasts, series x 60 days."""

import warnings

import lightgbm as lgb
import numpy as np
import xgboost as xgb

from src.forecasting.features import CATEGORICAL, POINT_FEATURES, FeatureBuilder
from src.forecasting.panel import HORIZON

THREADS = 8


def finalize(forecast: np.ndarray, builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    """Apply rules shared by every model: no negatives, and no sales when closed or unlisted."""
    if not np.isfinite(forecast).all():
        raise ValueError("model produced missing or infinite forecasts")
    result = np.maximum(forecast, 0).astype("float32")
    result[:, builder.closed[cutoff + 1 : cutoff + 1 + HORIZON]] = 0
    result[~builder.launched(cutoff)] = 0
    return result


def moving_average(builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    recent = builder.panel.sales[:, cutoff - 27 : cutoff + 1].mean(axis=1)
    return np.repeat(recent[:, None], HORIZON, axis=1)


def exponential_smoothing(builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    """Simple exponential smoothing on weekday-adjusted sales.

    Weekday factors are pooled per store because single products sell too rarely to
    estimate their own. The smoothing rate is chosen per series on past one-day errors.
    """
    sales = builder.panel.sales[:, cutoff - 181 : cutoff + 1].astype("float64")
    weekday = np.arange(sales.shape[1]) % 7
    factors = np.empty((len(sales), 7))
    for store in np.unique(builder.store):
        rows = builder.store == store
        totals = np.array([sales[rows][:, weekday == d].sum() for d in range(7)])
        factors[rows] = totals / totals.mean()
    adjusted = sales / factors[:, weekday]

    rates = np.array([0.02, 0.05, 0.1, 0.2, 0.3])
    level = np.repeat(adjusted[:, :28].mean(axis=1)[:, None], len(rates), axis=1)
    squared_error = np.zeros_like(level)
    for day in range(28, sales.shape[1]):
        squared_error += (sales[:, day, None] - level * factors[:, weekday[day], None]) ** 2
        level += rates * (adjusted[:, day, None] - level)
    best = level[np.arange(len(level)), squared_error.argmin(axis=1)]
    future = (np.arange(1, HORIZON + 1) + sales.shape[1] - 1) % 7
    return best[:, None] * factors[:, future]


def arima(history: np.ndarray, seasonal: bool) -> np.ndarray:
    """ARIMA(1,0,1), or SARIMA(1,0,1)(0,1,1) with a weekly season, for one series."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    fallback = np.full(HORIZON, history[-28:].mean())
    if history.std() == 0:
        return fallback
    options = {"seasonal_order": (0, 1, 1, 7)} if seasonal else {"trend": "c"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            model = SARIMAX(history.astype("float64"), order=(1, 0, 1), **options)
            forecast = model.fit(disp=False, maxiter=50).forecast(HORIZON)
        except (np.linalg.LinAlgError, ValueError):
            return fallback
    # A diverging fit is replaced rather than allowed to report absurd demand.
    sensible = np.isfinite(forecast).all() and forecast.max() <= 3 * history.max()
    return forecast if sensible else fallback


def fit_lightgbm(x: np.ndarray, y: np.ndarray, params: dict, rounds: int, names: list[str]):
    data = lgb.Dataset(
        x,
        y,
        feature_name=names,
        categorical_feature=[c for c in CATEGORICAL if c in names],
        free_raw_data=True,
    )
    options = {"num_threads": THREADS, "verbosity": -1, "seed": 7, "deterministic": True, **params}
    return lgb.train(options, data, num_boost_round=rounds)


def fit_xgboost(x: np.ndarray, y: np.ndarray, params: dict, rounds: int):
    """XGBoost with the same loss, tree size and learning rate as LightGBM."""
    options = {
        "objective": "reg:tweedie",
        "tweedie_variance_power": params["tweedie_variance_power"],
        "eta": params["learning_rate"],
        "max_leaves": params["num_leaves"],
        "max_depth": 0,
        "grow_policy": "lossguide",
        "min_child_weight": 50,
        "colsample_bytree": params["feature_fraction"],
        "lambda": params["lambda_l2"],
        "tree_method": "hist",
        "nthread": THREADS,
        "seed": 7,
    }
    return xgb.train(options, xgb.QuantileDMatrix(x, y), num_boost_round=rounds)


def predict_trees(model, builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    base = builder.origin_features(cutoff)
    forecast = np.empty((len(base), HORIZON), dtype="float32")
    for horizon in range(1, HORIZON + 1):
        x = np.hstack([base, builder.target_features(cutoff, horizon)])
        assert x.shape[1] == len(POINT_FEATURES)
        if isinstance(model, xgb.Booster):
            forecast[:, horizon - 1] = model.inplace_predict(x)
        else:
            forecast[:, horizon - 1] = model.predict(x, num_threads=THREADS)
    return forecast
