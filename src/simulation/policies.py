"""Compare inventory policies by replaying real M5 sales against simulated stock.

Sales are real. Stock, lead times and costs are simulated from configs/inventory.yaml.
Policies share the same demand, starting stock and random lead times, so differences come
from the policies alone. Unmet demand is lost, not backordered.
"""

from dataclasses import dataclass

import numpy as np

from src.optimization import inventory

WARM_UP_DAYS = 28
POLICIES = {
    "traditional": "Traditional",
    "forecast": "Forecast-based",
    "uncertainty": "Uncertainty-aware",
    "cost_aware": "Cost-aware",
}


@dataclass(frozen=True)
class Assumptions:
    lead_time_days: int
    lead_time_std: float
    service_level: float
    order_cost: float
    unit_cost_share: float
    holding_rate: float
    stockout_penalty_share: float


def policy_levels(
    policy: str,
    past: np.ndarray,
    expected: np.ndarray,
    upper: np.ndarray,
    price: np.ndarray,
    a: Assumptions,
) -> tuple[np.ndarray, np.ndarray]:
    """Reorder point and order batch, using only what is known on the review day.

    `past` holds the last 91 days of sales. `expected` and `upper` hold forecast totals
    for 7, 14, 30 and 60 days.
    """
    lead = a.lead_time_days
    if policy == "traditional":
        daily = past.mean(axis=1)
        yearly = daily * 365
    else:
        daily = inventory.demand_over(lead, expected) / lead
        yearly = expected[:, 2] / 30 * 365
    holding = price * a.unit_cost_share * a.holding_rate
    batch = np.maximum(inventory.economic_order_quantity(yearly, a.order_cost, holding), 1)
    if policy in ("uncertainty", "cost_aware"):
        service_level = a.service_level
        if policy == "cost_aware":
            stockout_cost = price * (1 - a.unit_cost_share + a.stockout_penalty_share)
            service_level = inventory.cost_based_service_level(
                yearly, batch, holding, stockout_cost
            )
        safety = inventory.uncertain_safety_stock(
            service_level, lead, a.lead_time_std, expected, upper
        )
    else:
        safety = inventory.safety_stock(
            a.service_level, lead, a.lead_time_std, daily, past.std(axis=1)
        )
    return inventory.reorder_point(daily, lead, safety), batch


def sample_lead_times(shape: tuple[int, int], a: Assumptions, seed: int) -> np.ndarray:
    draws = np.random.default_rng(seed).normal(a.lead_time_days, a.lead_time_std, shape)
    return np.clip(np.rint(draws), 1, 4 * a.lead_time_days).astype("int64")


def simulate(
    demand: np.ndarray,
    reorder_at: np.ndarray,
    batch: np.ndarray,
    start: np.ndarray,
    lead_times: np.ndarray,
) -> dict[str, np.ndarray]:
    """Run stock day by day. Levels have one column per seven-day review.

    Orders are placed after closing and arrive after closing `lead time` days later.
    """
    n, days = demand.shape
    rows = np.arange(n)
    arriving = np.zeros((n, days + lead_times.max() + 1))
    on_hand, on_order = start.astype("float64").copy(), np.zeros(n)
    stock, lost, ordered = (np.zeros((n, days)) for _ in range(3))
    for day in range(days):
        sold = np.minimum(on_hand, demand[:, day])
        lost[:, day] = demand[:, day] - sold
        on_hand = on_hand - sold + arriving[:, day]
        on_order -= arriving[:, day]
        level, size = reorder_at[:, day // 7], batch[:, day // 7]
        quantity = inventory.order_quantity(on_hand + on_order, level, size)
        arriving[rows, day + lead_times[:, day]] += quantity
        on_order += quantity
        stock[:, day], ordered[:, day] = on_hand, quantity
    return {"stock": stock, "lost": lost, "ordered": ordered, "on_order": on_order}


def costs(
    result: dict[str, np.ndarray], demand: np.ndarray, price: np.ndarray, a: Assumptions
) -> dict[str, float]:
    """Totals after the warm-up, in USD. `price` is per series and day."""
    days = slice(WARM_UP_DAYS, None)
    demand, price = demand[:, days], price[:, days]
    stock, lost, ordered = (result[k][:, days] for k in ("stock", "lost", "ordered"))
    unit_cost = price * a.unit_cost_share
    sold = demand - lost
    holding = float((stock * unit_cost).sum() * a.holding_rate / 365)
    ordering = float((ordered > 0).sum() * a.order_cost)
    margin_lost = float((lost * (price - unit_cost)).sum())
    penalty = float((lost * price).sum() * a.stockout_penalty_share)
    # Part of holding cost, shown separately: stock beyond 60 days of actual average sales.
    excess = np.maximum(stock - 60 * demand.mean(axis=1, keepdims=True), 0)
    average_stock_value = float((stock * unit_cost).sum() / stock.shape[1])
    cost_of_sales = float((sold * unit_cost).sum())
    return {
        "holdingCost": holding,
        "orderingCost": ordering,
        "stockoutCost": margin_lost + penalty,
        "totalCost": holding + ordering + margin_lost + penalty,
        "overstockCost": float((excess * unit_cost).sum() * a.holding_rate / 365),
        "lostSales": float((lost * price).sum()),
        "revenue": float((sold * price).sum()),
        "grossProfit": float((sold * (price - unit_cost)).sum()),
        "fillRate": float(sold.sum() / demand.sum()),
        "averageStockValue": average_stock_value,
        "turnover": cost_of_sales * 365 / stock.shape[1] / average_stock_value,
        "endingStockValue": float((stock[:, -1] * unit_cost[:, -1]).sum()),
        "orders": int((ordered > 0).sum()),
    }
