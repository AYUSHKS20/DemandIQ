"""Leakage-safe features for direct multi-horizon forecasting.

A forecast is made at the close of an origin day for a target day 1 to 60 days later.
Every sales feature looks back from the ORIGIN, never from the target, so it is known when
the forecast is made. Only the calendar and the published price come from the target day.
"""

import numpy as np

from src.forecasting.panel import HORIZON, Panel

LAGS = (1, 7, 14, 28)
WINDOWS = (7, 14, 28, 91, 364)
MIN_HISTORY = 364

ORIGIN_FEATURES = [
    *(f"lag_{k}" for k in LAGS),
    *(f"mean_{k}" for k in WINDOWS),
    "std_7",
    "std_28",
    "zero_share_28",
    "days_since_sale",
    "dept",
    "store",
]
TARGET_FEATURES = [
    "weekday_mean_4",
    "weekday_mean_13",
    "horizon",
    "day_of_week",
    "day_of_month",
    "month",
    "week_of_year",
    "event_type",
    "event_name",
    "event_next_day",
    "snap",
    "price",
    "price_change",
    "price_vs_91d",
]
POINT_FEATURES = ORIGIN_FEATURES + TARGET_FEATURES
CATEGORICAL = ["dept", "store", "event_type", "event_name"]

# Forecast windows in days after the origin: four totals, then weeks two to eight.
WINDOWS_AHEAD = [(1, 7), (1, 14), (1, 30), (1, 60)] + [(7 * w + 1, 7 * w + 7) for w in range(1, 8)]
WINDOW_FEATURES = ["window_start", "window_days", "event_days", "snap_days", "price_change"]
QUANTILE_FEATURES = ORIGIN_FEATURES + WINDOW_FEATURES


class FeatureBuilder:
    def __init__(self, panel: Panel):
        self.panel = panel
        self.dept = panel.series["dept_id"].astype("category").cat.codes.to_numpy("float32")
        self.store = panel.series["store_id"].astype("category").cat.codes.to_numpy("float32")
        listed = ~np.isnan(panel.price)
        self.launch = np.where(listed.any(axis=1), listed.argmax(axis=1), listed.shape[1])
        calendar = panel.calendar
        self.events = calendar["is_event"].to_numpy("float32")
        # Code 0 means no event.
        self.event_type, self.event_name = (
            (calendar[column].astype("category").cat.codes + 1).to_numpy("float32")
            for column in ("event_type_1", "event_name_1")
        )
        self.week = calendar["date"].dt.isocalendar().week.to_numpy("float32")
        self.day = calendar["date"].dt.day.to_numpy("float32")
        # Walmart closes on Christmas Day, so demand that day is zero by rule.
        self.closed = (calendar["event_name_1"] == "Christmas").fillna(False).to_numpy(bool)
        states = panel.series["state_id"].to_numpy()
        self.snap = np.zeros((len(states), len(calendar)), dtype="float32")
        for state in np.unique(states):
            self.snap[states == state] = calendar[f"snap_{state}"].to_numpy("float32")

    def launched(self, origin: int) -> np.ndarray:
        return self.launch <= origin

    def origin_features(self, origin: int) -> np.ndarray:
        if origin < MIN_HISTORY - 1:
            raise ValueError(f"origin {origin} has less than {MIN_HISTORY} days of history")
        past = self.panel.sales[:, : origin + 1]
        age = np.maximum(origin + 1 - self.launch, 1)
        columns = [past[:, -k] for k in LAGS]
        # Averages divide by days on sale, so new products are not diluted by empty days.
        columns += [past[:, -k:].sum(axis=1) / np.minimum(age, k) for k in WINDOWS]
        sold = past[:, -91:] > 0
        since = np.where(sold.any(axis=1), sold[:, ::-1].argmax(axis=1), 91)
        columns += [past[:, -7:].std(axis=1), past[:, -28:].std(axis=1)]
        columns += [(past[:, -28:] == 0).mean(axis=1), since, self.dept, self.store]
        return np.column_stack(columns).astype("float32")

    def target_features(self, origin: int, horizon: int) -> np.ndarray:
        if not 1 <= horizon <= HORIZON:
            raise ValueError(f"horizon must be between 1 and {HORIZON}")
        panel, target = self.panel, origin + horizon
        latest_same_weekday = target - 7 * ((horizon + 6) // 7)
        weekdays = latest_same_weekday - 7 * np.arange(13)
        history = panel.sales[:, weekdays]
        price = panel.price[:, target]
        recent_price = np.nanmean(
            np.where(self.launched(origin)[:, None], panel.price[:, origin - 90 : origin + 1], 1.0),
            axis=1,
        )
        row = panel.calendar.iloc[target]
        next_event = self.events[target + 1] if target + 1 < len(self.events) else 0
        n = len(price)
        columns = [history[:, :4].mean(axis=1), history.mean(axis=1), np.full(n, horizon)]
        for value in (
            row["day_of_week"],
            self.day[target],
            row["month"],
            self.week[target],
            self.event_type[target],
            self.event_name[target],
            next_event,
        ):
            columns.append(np.full(n, value))
        columns += [self.snap[:, target], price, price / panel.price[:, origin] - 1]
        columns.append(price / recent_price - 1)
        return np.column_stack(columns).astype("float32")

    def window_features(self, origin: int, start: int, end: int) -> np.ndarray:
        days = slice(origin + start, origin + end + 1)
        n = len(self.dept)
        price = self.panel.price[:, days].mean(axis=1) / self.panel.price[:, origin] - 1
        columns = [np.full(n, start), np.full(n, end - start + 1)]
        columns += [np.full(n, self.events[days].sum()), self.snap[:, days].sum(axis=1), price]
        return np.column_stack(columns).astype("float32")


def training_rows(
    builder: FeatureBuilder, cutoff: int, n_rows: int, seed: int, kind: str = "point"
) -> tuple[np.ndarray, np.ndarray]:
    """Sample past forecasts whose target days all fall on or before the cutoff.

    Origins are weekly over the year before the cutoff, so every season is represented.
    For kind "quantile" the target is average daily demand over a window.
    """
    rng = np.random.default_rng(seed)
    pairs = []
    for weeks_back in range(1, 53):
        origin, room = cutoff - 7 * weeks_back, 7 * weeks_back
        if kind == "point":
            options = [(h, h) for h in range(1, min(HORIZON, room) + 1)]
        else:
            options = [window for window in WINDOWS_AHEAD if window[1] <= room]
        chosen = rng.choice(len(options), size=min(4, len(options)), replace=False)
        pairs += [(origin, *options[i]) for i in chosen]

    per_pair = min(n_rows // len(pairs), len(builder.dept))
    features, targets, cached_origin, base = [], [], None, None
    for origin, start, end in pairs:
        if origin != cached_origin:
            cached_origin, base = origin, builder.origin_features(origin)
        rows = rng.permutation(np.flatnonzero(builder.launched(origin)))[:per_pair]
        if kind == "point":
            ahead = builder.target_features(origin, start)
        else:
            ahead = builder.window_features(origin, start, end)
        features.append(np.hstack([base[rows], ahead[rows]]))
        actual = builder.panel.sales[rows, origin + start : origin + end + 1]
        targets.append(actual.mean(axis=1))
    return np.vstack(features), np.concatenate(targets)
