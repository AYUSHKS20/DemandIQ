"""Write forecast, stock and model results for the website.

Run after forecast and simulate_inventory: python -m scripts.export_forecasts
"""

import json
from datetime import date

import numpy as np
import yaml

from src.analytics.items import build_scopes
from src.forecasting import evaluation as ev
from src.forecasting.settings import BACKTEST_DIR, load_builder, load_settings
from src.optimization.risk import LEVELS, RiskRules, assess_stock, demand_signals
from src.preprocessing.config import PROJECT_ROOT
from src.simulation.policies import Assumptions

MODELS = BACKTEST_DIR.parent
WEB = PROJECT_ROOT / "web"
HISTORY_DAYS = 120


def write(path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def read(name: str) -> dict:
    return json.loads((MODELS / name).read_text(encoding="utf-8"))


def risk_summary(scopes: dict, assumed: Assumptions, rules: RiskRules) -> dict:
    """Counts per store and category, and the most urgent products across all stores."""
    counts, urgent = {}, []
    for store, scope in scopes.items():
        if store == ev.ALL:
            continue
        columns = {
            k: np.array(scope[k], dtype="float64")
            for k in (
                "onHand",
                "onOrder",
                "expected",
                "upper",
                "price",
                "last28",
                "previous84",
                "mean91",
                "std91",
                "daysSinceSale",
            )
        }
        result = assess_stock(
            columns["onHand"],
            columns["onOrder"],
            columns["expected"],
            columns["upper"],
            columns["price"],
            assumed,
            rules,
        )
        signals = demand_signals(
            columns["last28"],
            columns["previous84"],
            columns["mean91"],
            columns["std91"],
            columns["daysSinceSale"],
            rules,
        )
        category = np.array([item.split("_")[0] for item in scope["item"]])
        unit_cost = columns["price"] * assumed.unit_cost_share
        for name in np.unique(category):
            chosen = category == name
            counts.setdefault(store, {})[name] = {
                **{
                    label: int((result["level"][chosen] == i).sum())
                    for i, label in enumerate(LEVELS)
                },
                "overstocked": int((result["excess"][chosen] > 0).sum()),
                "stockValue": round(float((columns["onHand"] * unit_cost)[chosen].sum())),
                "excessValue": round(float((result["excess"] * unit_cost)[chosen].sum())),
                "rising": int((signals[chosen] == "Rising").sum()),
                "falling": int((signals[chosen] == "Falling").sum()),
                "noRecentSales": int((signals[chosen] == "No recent sales").sum()),
            }
        weekly_value = columns["expected"][:, 0] * columns["price"]
        for i in np.flatnonzero(result["level"] == 0):
            urgent.append(
                {
                    "store": store,
                    "item": scope["item"][i],
                    "onHand": scope["onHand"][i],
                    "onOrder": scope["onOrder"][i],
                    "next7": scope["expected"][i][0],
                    "order": int(result["quantity"][i]),
                    "weeklyRevenue": round(float(weekly_value[i]), 2),
                }
            )
    urgent.sort(key=lambda row: -row["weeklyRevenue"])
    per_group = {}
    kept = []
    for row in urgent:  # enough for every store and category filter on the overview
        key = (row["store"], row["item"].split("_")[0])
        per_group[key] = per_group.get(key, 0) + 1
        if per_group[key] <= 8:
            kept.append(row)
    return {"counts": counts, "urgent": kept}


def daily_groups(builder, point: np.ndarray, bands: dict) -> dict:
    groups: dict = {}
    for level, store, category, members in ev.aggregate_groups(builder):
        future = point[members].sum(axis=0).astype("float64")
        lower, upper = ev.expand_bands(bands[level], future)
        history = builder.panel.sales[members][:, -HISTORY_DAYS:].sum(axis=0)
        groups.setdefault(store, {})[category] = {
            "history": np.rint(history).astype(int).tolist(),
            "expected": np.round(future, 1).tolist(),
            "lower": np.rint(lower).astype(int).tolist(),
            "upper": np.rint(upper).astype(int).tolist(),
        }
    return groups


def main() -> None:
    settings = load_settings()
    inventory = yaml.safe_load((PROJECT_ROOT / "configs/inventory.yaml").read_text("utf-8"))
    assumed, rules = Assumptions(**inventory["assumptions"]), RiskRules(**inventory["risk"])
    builder = load_builder(settings)
    final, stock = np.load(MODELS / "final/forecast.npz"), np.load(MODELS / "simulated_stock.npz")
    bands = np.load(MODELS / "final/daily_bands.npz")

    scopes = build_scopes(builder, final["point"], final["item_store"], final["product"], stock)
    for store, scope in scopes.items():
        write(WEB / "public/data/items" / f"{store}.json", scope)
    metadata = read("final/metadata.json")
    write(
        WEB / "data/forecast.json",
        {
            **metadata,
            "historyDays": HISTORY_DAYS,
            "groups": daily_groups(builder, final["point"], bands),
        },
    )
    write(WEB / "data/models.json", read("evaluation.json"))
    write(WEB / "data/simulation.json", read("simulation.json"))
    write(
        WEB / "data/inventory.json",
        {
            "assumptions": inventory["assumptions"],
            "rules": inventory["risk"],
            "classification": inventory["classification"],
            "asOf": metadata["trainedThrough"],
            **risk_summary(scopes, assumed, rules),
        },
    )
    size = sum(f.stat().st_size for f in (WEB / "public/data/items").iterdir()) / 1e6
    print(f"{date.today()} wrote {len(scopes)} product files, {size:.1f} MB")


if __name__ == "__main__":
    main()
