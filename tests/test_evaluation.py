import numpy as np
import pytest

from src.forecasting import evaluation as ev


def test_model_choice_uses_validation_rmsse_at_the_longest_horizon():
    def scores(rmsse, wape):
        return {7: {"rmsse": 0.1, "wape": 0.1}, 60: {"rmsse": rmsse, "wape": wape}}

    assert ev.choose_model({"a": scores(0.8, 0.5), "b": scores(0.7, 0.9)}) == "b"


def test_average_skips_undefined_metrics():
    folds = [{"m": {60: {"mase": 1.0, "wape": None}}}, {"m": {60: {"mase": 3.0, "wape": None}}}]
    assert ev.average(folds) == {"m": {60: {"mase": 2.0, "wape": None}}}


def test_daily_bands_cover_the_ratios_they_were_fitted_on():
    rng = np.random.default_rng(0)
    forecast = np.full((10, 60), 100.0)
    forecast[:, 5] = 0  # closed day
    actual = forecast * rng.normal(1.05, 0.1, forecast.shape)
    bands = ev.fit_daily_bands([{"store": (actual, forecast)}])
    lower, upper = ev.expand_bands(bands["store"], forecast[0])
    assert lower[5] == upper[5] == 0
    assert (lower[6] < 105) and (upper[6] > 105)
    result = ev.daily_band_coverage(bands, {"store": (actual, forecast)})
    assert result["store"] == pytest.approx(0.9, abs=0.02)


def test_sum_over_stores_groups_by_product():
    values = np.array([[1.0, 2], [3, 4], [5, 6]])
    assert ev.sum_over_stores(values, np.array([0, 1, 0])).tolist() == [[6, 8], [3, 4]]
