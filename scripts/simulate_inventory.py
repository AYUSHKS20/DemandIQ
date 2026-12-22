"""Compare inventory policies on real sales with simulated stock.

Run after backtest: python -m scripts.simulate_inventory
"""

import json
import logging
from dataclasses import asdict, replace

import numpy as np
import yaml

from src.forecasting import evaluation as ev
from src.forecasting import intervals
from src.forecasting.settings import BACKTEST_DIR, load_builder, load_settings
from src.preprocessing.config import PROJECT_ROOT
from src.simulation import policies

logger = logging.getLogger("simulate")
OUTPUT = BACKTEST_DIR.parent / "simulation.json"
STOCK = BACKTEST_DIR.parent / "simulated_stock.npz"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = load_settings()
    inventory = yaml.safe_load((PROJECT_ROOT / "configs/inventory.yaml").read_text("utf-8"))
    base = policies.Assumptions(**inventory["assumptions"])
    builder = load_builder(settings)
    panel, last = builder.panel, builder.panel.last_day
    start = last - max(settings["validation_offsets"])
    rows = np.flatnonzero(builder.launched(start))

    # Intervals are calibrated on a fold that ended before the simulation begins.
    offset = settings["tuning_offset"]
    fold = ev.calibration_fold(builder, offset, BACKTEST_DIR / f"offset_{offset}", False)
    edges = [0, 1, -1]  # the simulation needs only the 5%, 50% and 95% levels
    fold = (fold[0][..., edges], *fold[1:])
    offsets = intervals.calibrate([fold], [settings["quantiles"][i] for i in edges])
    stored = np.load(BACKTEST_DIR / "simulation_forecasts.npz")
    weeks = []
    for week, origin in enumerate(range(start, last, 7)):
        group = intervals.volume_group(builder, origin)
        padded = np.zeros((len(group), offsets.shape[1], 3))
        padded[:, :4] = stored["quantiles"][week]
        upper = intervals.apply_calibration(padded, group, offsets)[rows, :4, 2]
        expected = stored["point"][week][rows].astype("float64")
        weeks.append(
            (
                panel.sales[rows, origin - 90 : origin + 1],
                expected,
                upper,
                panel.price[rows, origin],
            )
        )

    demand = panel.sales[rows, start + 1 : last + 1].astype("float64")
    price = panel.price[rows, start + 1 : last + 1].astype("float64")

    def run(assumed: policies.Assumptions, keep_stock: bool = False) -> dict:
        lead_times = policies.sample_lead_times(demand.shape, assumed, settings["seed"])
        outcome, opening = {}, None
        for policy in policies.POLICIES:
            levels = [policies.policy_levels(policy, *week, assumed) for week in weeks]
            reorder_at, batch = (np.column_stack(side) for side in zip(*levels, strict=True))
            if opening is None:  # every policy opens with the same stock
                opening = np.ceil(reorder_at[:, 0] + batch[:, 0] / 2)
            result = policies.simulate(demand, reorder_at, batch, opening, lead_times)
            outcome[policy] = policies.costs(result, demand, price, assumed)
            if keep_stock and policy == "traditional":
                on_hand, on_order = (np.zeros(len(panel.series)) for _ in range(2))
                on_hand[rows], on_order[rows] = result["stock"][:, -1], result["on_order"]
                np.savez(STOCK, on_hand=on_hand, on_order=on_order)
        return outcome

    dates = panel.calendar["date"].dt.strftime("%Y-%m-%d")
    report = {
        "from": dates[start + 1 + policies.WARM_UP_DAYS],
        "to": dates[last],
        "warmUpDays": policies.WARM_UP_DAYS,
        "series": len(rows),
        "forecastModel": "lightgbm",
        "assumptions": asdict(base),
        "policies": run(base, keep_stock=True),
        "sensitivity": {},
    }
    for name, change in inventory["sensitivity"].items():
        report["sensitivity"][name] = run(replace(base, **change))
        logger.info("Finished: %s", name)
    OUTPUT.write_text(json.dumps(report, indent=1), encoding="utf-8")
    for name, outcome in {"base": report["policies"], **report["sensitivity"]}.items():
        print(name)
        for policy, c in outcome.items():
            print(
                f"  {policy:12} total {c['totalCost']:12,.0f}  holding {c['holdingCost']:10,.0f}  "
                f"orders {c['orderingCost']:10,.0f}  stockout {c['stockoutCost']:10,.0f}  "
                f"fill {c['fillRate']:.4f}  turns {c['turnover']:.1f}"
            )


if __name__ == "__main__":
    main()
