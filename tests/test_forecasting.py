import numpy as np
import pandas as pd
import pytest

from src.forecasting import features, metrics, models
from src.forecasting.features import FeatureBuilder, training_rows
from src.forecasting.panel import HORIZON, Panel, extend_calendar

DAYS = 800


@pytest.fixture
def panel():
    rng = np.random.default_rng(0)
    series = pd.DataFrame(
        [
            (f"FOODS_1_{i:03d}", "FOODS_1", "FOODS", store, store[:2])
            for store in ("CA_1", "TX_1")
            for i in range(6)
        ],
        columns=["item_id", "dept_id", "cat_id", "store_id", "state_id"],
    )
    dates = pd.date_range("2013-07-27", periods=DAYS + HORIZON)
    calendar = pd.DataFrame({"date": dates, "day_of_week": dates.day_of_week})
    calendar["month"] = dates.month
    christmas = (dates.month == 12) & (dates.day == 25)
    calendar["event_name_1"] = np.where(christmas, "Christmas", None)
    calendar["event_type_1"] = np.where(christmas, "National", None)
    calendar["is_event"] = christmas
    for state in ("CA", "TX", "WI"):
        calendar[f"snap_{state}"] = dates.day <= 10
    sales = rng.poisson(np.linspace(0.3, 6, 12)[:, None], (12, DAYS)).astype("float32")
    price = np.full((12, DAYS + HORIZON), 2.0, dtype="float32")
    price[0, : DAYS - 20], sales[0, : DAYS - 20] = np.nan, 0  # launched 20 days ago
    price[1, : DAYS + 5], sales[1] = np.nan, 0  # launches after the last sales day
    return Panel(series, calendar, sales, price)


def with_changed_future(panel, day):
    changed = panel.sales.copy()
    changed[:, day + 1 :] = 9999
    return Panel(panel.series, panel.calendar, changed, panel.price)


def test_features_never_see_sales_after_the_origin(panel):
    origin = 600
    honest, tampered = FeatureBuilder(panel), FeatureBuilder(with_changed_future(panel, origin))
    np.testing.assert_array_equal(honest.origin_features(origin), tampered.origin_features(origin))
    for horizon in range(1, HORIZON + 1):
        np.testing.assert_array_equal(
            honest.target_features(origin, horizon), tampered.target_features(origin, horizon)
        )


@pytest.mark.parametrize("kind", ["point", "quantile"])
def test_training_rows_never_use_sales_after_the_cutoff(panel, kind):
    cutoff = 730
    honest = training_rows(FeatureBuilder(panel), cutoff, 2000, 1, kind)
    tampered = training_rows(
        FeatureBuilder(with_changed_future(panel, cutoff)), cutoff, 2000, 1, kind
    )
    np.testing.assert_array_equal(honest[0], tampered[0])
    np.testing.assert_array_equal(honest[1], tampered[1])


@pytest.mark.parametrize("name", ["moving_average", "exponential_smoothing"])
def test_baselines_never_use_sales_after_the_cutoff(panel, name):
    forecast = getattr(models, name)
    honest = forecast(FeatureBuilder(panel), 700)
    tampered = forecast(FeatureBuilder(with_changed_future(panel, 700)), 700)
    np.testing.assert_array_equal(honest, tampered)


def test_lags_and_weekday_history_point_at_the_right_days(panel):
    counting = np.tile(np.arange(DAYS, dtype="float32"), (12, 1))
    builder = FeatureBuilder(Panel(panel.series, panel.calendar, counting, panel.price))
    base = dict(zip(features.ORIGIN_FEATURES, builder.origin_features(600)[5], strict=True))
    assert [base[f"lag_{k}"] for k in (1, 7, 14, 28)] == [600, 594, 587, 573]
    assert base["mean_7"] == 597
    # Target day 610 shares its weekday with days 596, 589, 582 and 575.
    ahead = dict(zip(features.TARGET_FEATURES, builder.target_features(600, 10)[5], strict=True))
    assert ahead["weekday_mean_4"] == np.mean([596, 589, 582, 575])
    # A target exactly one week ahead may use the origin day itself.
    ahead = dict(zip(features.TARGET_FEATURES, builder.target_features(600, 7)[5], strict=True))
    assert ahead["weekday_mean_4"] == np.mean([600, 593, 586, 579])


def test_new_products_average_only_over_days_on_sale(panel):
    builder = FeatureBuilder(panel)
    last = panel.last_day
    row = dict(zip(features.ORIGIN_FEATURES, builder.origin_features(last)[0], strict=True))
    assert row["mean_364"] == pytest.approx(panel.sales[0, -20:].mean(), rel=1e-5)


def test_exponential_smoothing_learns_the_weekly_pattern(panel):
    pattern = np.array([1, 2, 3, 4, 5, 6, 7], dtype="float32")
    sales = np.tile(np.resize(pattern, DAYS), (12, 1))
    builder = FeatureBuilder(Panel(panel.series, panel.calendar, sales, panel.price))
    forecast = models.exponential_smoothing(builder, 699)
    np.testing.assert_allclose(forecast[3], np.resize(pattern, 700 + HORIZON)[700:], rtol=1e-3)


def test_tree_models_give_finite_nonnegative_forecasts(panel):
    builder = FeatureBuilder(panel)
    cutoff = panel.last_day
    x, y = training_rows(builder, cutoff, 2000, 1)
    params = {
        "objective": "tweedie",
        "tweedie_variance_power": 1.1,
        "num_leaves": 7,
        "learning_rate": 0.1,
        "min_data_in_leaf": 5,
        "feature_fraction": 0.8,
        "lambda_l2": 1.0,
    }
    for model in (
        models.fit_lightgbm(x, y, params, 20, features.POINT_FEATURES),
        models.fit_xgboost(x, y, params, 20),
    ):
        forecast = models.finalize(models.predict_trees(model, builder, cutoff), builder, cutoff)
        assert forecast.shape == (12, HORIZON) and (forecast >= 0).all()
        assert (forecast[1] == 0).all()  # not launched yet
        assert forecast[11].mean() > forecast[2].mean()


def test_finalize_applies_closures_and_rejects_bad_values(panel):
    builder = FeatureBuilder(panel)
    christmas = int(np.flatnonzero(builder.closed)[0])
    result = models.finalize(np.full((12, HORIZON), -1.0) + 3, builder, christmas - 4)
    assert (result[:, 3] == 0).all() and (result[2, 4:] == 2).all()
    with pytest.raises(ValueError, match="missing or infinite"):
        models.finalize(np.full((12, HORIZON), np.nan), builder, 700)


def test_arima_handles_flat_and_seasonal_series():
    assert (models.arima(np.zeros(120), seasonal=False) == 0).all()
    weekly = np.resize([2.0, 2, 2, 2, 5, 9, 8], 210) + np.random.default_rng(0).normal(0, 0.2, 210)
    forecast = models.arima(weekly, seasonal=True)
    np.testing.assert_allclose(forecast[:7], [2, 2, 2, 2, 5, 9, 8], atol=0.6)


def test_metrics_match_hand_calculation():
    history = np.array([[0, 1, 2, 3, 4, 5, 6, 7, 8]], dtype=float)
    scales = metrics.series_scales(history, np.array([0]))
    assert scales[0] == [7] and scales[1] == [1]
    result = metrics.accuracy(np.array([[2.0, 0, 4]]), np.array([[1.0, 0, 6]]), scales)
    assert result["mae"] == 1 and result["wape"] == 0.5
    assert result["rmse"] == pytest.approx((5 / 3) ** 0.5)
    assert result["mase"] == pytest.approx(1 / 7) and result["rmsse"] == pytest.approx(
        (5 / 3) ** 0.5
    )
    assert result["bias"] == pytest.approx(1 / 6)


def test_metrics_survive_zero_demand():
    scales = metrics.series_scales(np.zeros((2, 30)), np.array([0, 0]))
    result = metrics.accuracy(np.zeros((2, 5)), np.zeros((2, 5)), scales)
    assert result["mae"] == 0
    assert result["wape"] is None and result["mase"] is None and result["rmsse"] is None


def test_calendar_extension_follows_the_monthly_snap_pattern():
    dates = pd.date_range("2016-04-02", periods=79)  # Saturday to Sunday 2016-06-19
    calendar = pd.DataFrame({"date": dates, "day_number": range(1, 80), "is_event": False})
    calendar["day_of_week"], calendar["month"], calendar["year"] = (
        dates.day_of_week,
        dates.month,
        2016,
    )
    calendar["wm_yr_wk"] = np.arange(79) // 7
    for state in ("CA", "TX", "WI"):
        calendar[f"snap_{state}"] = dates.day <= 20
    longer = extend_calendar(calendar, 4)
    assert longer["date"].iloc[-1] == pd.Timestamp("2016-06-23")
    assert longer["snap_CA"].iloc[-4:].tolist() == [True, False, False, False]
    with pytest.raises(ValueError, match="last published week"):
        extend_calendar(calendar, 8)


def test_lstm_training_never_uses_sales_after_the_cutoff(panel):
    pytest.importorskip("torch", reason="needs requirements-lstm.txt")
    from src.forecasting.lstm import fit_lstm, predict_lstm

    wide = Panel(
        pd.concat([panel.series] * 50, ignore_index=True),
        panel.calendar,
        np.tile(panel.sales, (50, 1)),
        np.tile(panel.price, (50, 1)),
    )
    results = []
    for candidate in (wide, with_changed_future(wide, 700)):
        builder = FeatureBuilder(candidate)
        results.append(predict_lstm(fit_lstm(builder, 700, seed=1, steps=3), builder, 700))
    assert np.isfinite(results[0]).all() and results[0].shape == (600, HORIZON)
    np.testing.assert_array_equal(*results)


def test_calibration_reaches_its_target_and_keeps_order():
    from src.forecasting import intervals

    rng = np.random.default_rng(3)
    n, windows = 8000, len(intervals.WINDOWS_AHEAD)
    rate = rng.uniform(2, 60, (n, 1)) * np.ones((1, windows))
    group = np.arange(n) % 4
    # Raw bounds are far too narrow on purpose.
    raw = np.stack([rate * 0.95, rate, rate * 1.02, rate * 1.05], axis=2)
    past, new = rng.poisson(rate), rng.poisson(rate)
    levels = [0.05, 0.5, 0.8, 0.95]
    offsets = intervals.calibrate([(raw, past, group)], levels)
    result = intervals.apply_calibration(raw, group, offsets)
    assert (np.diff(result, axis=2) >= 0).all() and (result >= 0).all()
    assert intervals.coverage(raw, new)["inside"].max() < 0.6
    after = intervals.coverage(result, new)
    np.testing.assert_allclose(after["inside"], 0.9, atol=0.03)
    np.testing.assert_allclose(after["below"][:, 2], 0.8, atol=0.03)
    loss = intervals.pinball_loss(result, new, levels).mean()
    assert loss < intervals.pinball_loss(raw, new, levels).mean()


def test_pinball_loss_matches_hand_calculation():
    from src.forecasting import intervals

    loss = intervals.pinball_loss(np.array([[[10.0, 10.0]]]), np.array([[14.0]]), [0.5, 0.9])
    np.testing.assert_allclose(loss, [[2, 3.6]])


def test_quantile_ranges_scale_with_each_products_volume(panel):
    from src.forecasting import intervals

    builder = FeatureBuilder(panel)
    params = {
        "num_leaves": 7,
        "learning_rate": 0.1,
        "min_data_in_leaf": 20,
        "feature_fraction": 1.0,
        "lambda_l2": 1.0,
    }
    fitted = intervals.fit_quantiles(builder, 739, 2400, [0.05, 0.5, 0.95], params, 1)
    lower, median, upper = intervals.predict_quantiles(fitted, builder, 739)[11, 3]
    # The fastest seller averages 6 a day, so 60 days should come close to 360 units.
    assert 200 < lower < median < upper < 520
