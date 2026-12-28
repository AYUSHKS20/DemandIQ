"""Decide whether a prepared dataset is good enough to train on, and find its seasons."""

from functools import cache

import numpy as np
import pandas as pd
import yaml
from scipy.stats import f_oneway

from src.preprocessing.config import PROJECT_ROOT
from src.workspace.periods import SERIES, to_period

READY = "Ready"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@cache
def load_rules() -> dict:
    return yaml.safe_load((PROJECT_ROOT / "configs" / "workspace.yaml").read_text("utf-8"))


def _min_history(frequency: str) -> int:
    limits = load_rules()["readiness"]["min_history"]
    return limits["monthly" if frequency.startswith("month") else frequency]


def assess_series(sales: pd.DataFrame, frequency: str) -> pd.DataFrame:
    """Say for each product in each store whether it can be forecast from its own history."""
    rules = load_rules()["readiness"]
    rows = sales[[*SERIES, "units"]].assign(period=to_period(sales["date"], frequency))
    result = rows.groupby(SERIES).agg(
        first=("period", "min"), recorded=("period", "size"), units=("units", "sum")
    )
    store_end = rows.groupby("store")["period"].max()
    end = store_end.reindex(result.index.get_level_values("store")).to_numpy()
    result["history"] = end - result["first"] + 1
    result["status"] = np.select(
        [
            result["units"] <= 0,
            result["history"] < _min_history(frequency),
            result["recorded"] / result["history"] < rules["fail_below"],
        ],
        ["Never sold", "Not enough history", "Too many missing periods"],
        default=READY,
    )
    return result.reset_index()[[*SERIES, "history", "recorded", "units", "status"]]


def assess(series: pd.DataFrame, usable: int, considered: int, frequency: str) -> dict:
    """Essential checks. `considered` leaves out exact copies, which do no harm."""
    rules = load_rules()["readiness"]
    checks = []

    def check(name: str, status: str, detail: str) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    def grade(share: float) -> str:
        if share < rules["fail_below"]:
            return "fail"
        return "warn" if share < rules["warn_below"] else "pass"

    share = usable / considered
    check("Usable rows", grade(share), f"{share:.1%} of rows could be used")

    needed, longest = _min_history(frequency), int(series["history"].max())
    unit = {"daily": "days", "weekly": "weeks"}.get(frequency, "months")
    check(
        "Length of history",
        "pass" if longest >= needed else "fail",
        f"{longest} {unit} of history; at least {needed} are needed",
    )

    share = series["recorded"].sum() / series["history"].sum()
    detail = f"{share:.1%} of {unit} have a record, counted per product and store"
    if grade(share) != "pass":
        detail += ". If a missing row means that nothing was sold, prepare the file that way"
    check("Missing periods", grade(share), detail)

    ready = int((series["status"] == READY).sum())
    status = "fail" if ready == 0 else "warn" if ready < len(series) else "pass"
    detail = f"{ready:,} of {len(series):,} products in stores can be forecast from their history"
    check("Products ready", status, detail)
    return {"ready": all(item["status"] != "fail" for item in checks), "checks": checks}


def _demand_index(sales: pd.DataFrame) -> pd.Series:
    """Demand per date compared with normal, where 1 is normal.

    Each date is compared with the usual sales of the products recorded on that date. Plain
    totals would dip whenever rows are missing and look like a season.
    """
    rows = sales[~sales["is_outlier"]]
    usual = rows.groupby(SERIES)["units"].transform("mean")
    totals = pd.DataFrame({"units": rows["units"], "usual": usual}).groupby(rows["date"]).sum()
    totals = totals[totals["usual"] > 0]
    return totals["units"] / totals["usual"]


def _pattern(values: pd.Series, groups: np.ndarray, names: dict) -> dict:
    """Test whether groups such as weekdays differ by more than chance."""
    rules = load_rules()["seasonality"]
    parts = [part.to_numpy() for _, part in values.groupby(groups)]
    if values.std() < 1e-9:
        return {"status": "not found", "strength": 0.0}
    within = sum(((part - part.mean()) ** 2).sum() for part in parts)
    total = float(((values - values.mean()) ** 2).sum())
    n, k = len(values), len(parts)
    # Share of variation explained, corrected for what chance alone would explain.
    strength = max(1 - (within / (n - k)) / (total / (n - 1)), 0.0)
    p_value = 0.0 if within < 1e-12 * total else float(f_oneway(*parts).pvalue)
    result = {"status": "not found", "strength": round(float(strength), 3)}
    if p_value <= rules["possible_p_value"] and strength >= rules["min_strength"]:
        means = values.groupby(groups).mean() / values.mean()
        result |= {
            "status": "found" if p_value <= rules["max_p_value"] else "possible",
            "highest": names[means.idxmax()],
            "highest_vs_average": round(float(means.max() - 1), 3),
            "lowest": names[means.idxmin()],
            "lowest_vs_average": round(float(means.min() - 1), 3),
        }
    return result


def find_seasons(sales: pd.DataFrame, frequency: str) -> dict:
    """Look for a pattern within the week and within the year, in all sales together."""
    rules = load_rules()["seasonality"]
    unknown = {"status": "not enough history"}
    seasons = {"weekly": {"status": "not applicable"}, "yearly": dict(unknown)}
    index = _demand_index(sales)
    if index.empty:
        return seasons
    if frequency == "daily":
        full = index.asfreq("D")
        # Dividing by the surrounding week removes trends and longer seasons.
        level = full.rolling(7, center=True, min_periods=5).mean()
        ratio = (full / level.where(level > 0)).dropna()
        seasons["weekly"] = dict(unknown)
        weekdays = ratio.index.day_of_week.to_numpy()
        counts = np.bincount(weekdays, minlength=7)
        if (counts[counts > 0] >= rules["min_weeks"]).all() and (counts > 0).sum() >= 5:
            seasons["weekly"] = _pattern(ratio, weekdays, dict(enumerate(WEEKDAYS)))

    months = index.groupby(index.index.to_period("M")).agg(["mean", "size"])
    # The first and last month may be cut short, so they need about as many dates as the rest.
    months = months.loc[months["size"] >= 0.8 * months["size"].median(), "mean"]
    if len(months) >= rules["min_months"]:
        full = months.reindex(pd.period_range(months.index[0], months.index[-1], freq="M"))
        # Dividing by the surrounding year removes rises and falls that are not seasonal. Half
        # weights at both ends keep the average centred on the month itself.
        weights = np.array([0.5, *[1.0] * 11, 0.5]) / 12
        year = full.rolling(13, center=True).apply(lambda part: part @ weights, raw=True)
        ratio = (full / year.where(year > 0)).dropna()
        month = ratio.index.month.to_numpy()
        if (np.bincount(month, minlength=13)[1:] >= 2).all():
            names = {number: pd.Timestamp(2000, number, 1).month_name() for number in range(1, 13)}
            seasons["yearly"] = _pattern(ratio, month, names)
    return seasons
