"""Stock risk levels and demand signals. web/lib/inventory.ts must follow the same rules."""

from dataclasses import dataclass

import numpy as np

from src.optimization import inventory
from src.simulation.policies import Assumptions

LEVELS = ["Critical", "High", "Medium", "Low"]


@dataclass(frozen=True)
class RiskRules:
    overstock_cover_days: float
    reorder_soon_days: float
    dead_stock_days: int
    slow_units_per_week: float


def assess_stock(
    on_hand: np.ndarray,
    on_order: np.ndarray,
    expected: np.ndarray,
    upper: np.ndarray,
    price: np.ndarray,
    a: Assumptions,
    rules: RiskRules,
) -> dict[str, np.ndarray]:
    """Risk level, reorder quantities and excess stock per product in one store."""
    lead = a.lead_time_days
    lead_demand = inventory.demand_over(lead, expected)
    daily = lead_demand / lead
    monthly_rate = expected[:, 2] / 30
    safety = inventory.uncertain_safety_stock(
        a.service_level, lead, a.lead_time_std, expected, upper
    )
    reorder_at = inventory.reorder_point(daily, lead, safety)
    holding = price * a.unit_cost_share * a.holding_rate
    batch = np.maximum(
        inventory.economic_order_quantity(monthly_rate * 365, a.order_cost, holding), 1
    )
    position = inventory.inventory_position(on_hand, on_order)
    active = expected[:, 2] > 0
    days_to_reorder = np.divide(
        np.maximum(position - reorder_at, 0),
        daily,
        out=np.full(len(daily), np.inf),
        where=daily > 0,
    )
    level = np.select(
        [
            ~active,
            (on_hand <= 0) | (position < lead_demand),
            position <= reorder_at,
            days_to_reorder <= rules.reorder_soon_days,
        ],
        [3, 0, 1, 2],
        default=3,
    )
    excess = np.maximum(on_hand - rules.overstock_cover_days * monthly_rate, 0)
    quantity = np.where(active, inventory.order_quantity(position, reorder_at, batch), 0)
    return {
        "level": level,
        "safety": safety,
        "reorder_at": reorder_at,
        "batch": batch,
        "quantity": quantity,
        "days_to_reorder": days_to_reorder,
        # Whole units only: a fraction of one unit is not worth acting on.
        "excess": np.floor(excess),
    }


def demand_signals(
    last_28: np.ndarray,
    previous_84: np.ndarray,
    mean_91: np.ndarray,
    std_91: np.ndarray,
    days_since_sale: np.ndarray,
    rules: RiskRules,
) -> np.ndarray:
    """One signal per product, from real sales only. Empty text means nothing unusual.

    Rising and falling demand must be large (30% down or 40% up) and unlikely to be noise,
    given how much this product's daily sales normally vary.
    """
    usual = previous_84 / 3
    noise = np.maximum(
        np.divide(std_91**2, mean_91, out=np.ones(len(mean_91)), where=mean_91 > 0), 1
    )
    score = (last_28 - usual) / np.sqrt(np.maximum(usual * noise, 1))
    return np.select(
        [
            days_since_sale >= rules.dead_stock_days,
            (last_28 <= 0.7 * usual) & (score < -2.5),
            (last_28 >= 1.4 * usual) & (score > 2.5),
            mean_91 * 7 < rules.slow_units_per_week,
        ],
        ["No recent sales", "Falling", "Rising", "Slow"],
        default="",
    )
