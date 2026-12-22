"""Inventory formulas. All functions accept single numbers or arrays."""

import numpy as np
from scipy.stats import norm

WINDOW_KNOTS = np.array([0, 7, 14, 30, 60])


def _require_non_negative(**values) -> None:
    for name, value in values.items():
        value = np.asarray(value, dtype="float64")
        if not np.isfinite(value).all() or (value < 0).any():
            raise ValueError(f"{name} must be zero or more")


def service_factor(service_level):
    level = np.asarray(service_level, dtype="float64")
    if not ((level >= 0.5) & (level < 1)).all():
        raise ValueError("service level must be at least 0.5 and below 1")
    return norm.ppf(level)


def cost_based_service_level(annual_demand, batch, annual_holding_cost, stockout_cost):
    """Service level at which one more unit of safety stock costs as much as it saves.

    Holding a spare unit through an order cycle costs holding x batch / demand. It saves
    the stockout cost with probability (1 - service level). Kept between 50% and 99.9%.
    """
    _require_non_negative(demand=annual_demand, batch=batch, stockout_cost=stockout_cost)
    holding = np.asarray(annual_holding_cost) * batch
    benefit = np.asarray(stockout_cost) * annual_demand
    total = holding + benefit
    level = np.divide(benefit, total, out=np.full(np.shape(total), 0.5), where=total > 0)
    return np.clip(level, 0.5, 0.999)


def safety_stock(service_level, lead_time, lead_time_std, daily_demand, daily_std):
    """z x sqrt(lead time x demand variance + demand squared x lead time variance)."""
    _require_non_negative(
        lead_time=lead_time, lead_time_std=lead_time_std, demand=daily_demand, std=daily_std
    )
    variance = lead_time * np.square(daily_std) + np.square(daily_demand) * lead_time_std**2
    return service_factor(service_level) * np.sqrt(variance)


def reorder_point(daily_demand, lead_time, safety):
    _require_non_negative(demand=daily_demand, lead_time=lead_time, safety_stock=safety)
    return daily_demand * lead_time + safety


def economic_order_quantity(annual_demand, order_cost, annual_holding_cost):
    _require_non_negative(demand=annual_demand, order_cost=order_cost)
    if (np.asarray(annual_holding_cost) <= 0).any():
        raise ValueError("holding cost must be above zero")
    return np.sqrt(2 * np.asarray(annual_demand) * order_cost / annual_holding_cost)


def inventory_position(available, on_order, backorders=0):
    _require_non_negative(available=available, on_order=on_order, backorders=backorders)
    return np.asarray(available) + on_order - backorders


def demand_over(days: float, totals: np.ndarray) -> np.ndarray:
    """Expected demand over any number of days, from totals for 7, 14, 30 and 60 days."""
    if not 0 < days <= WINDOW_KNOTS[-1]:
        raise ValueError("days must be above 0 and at most 60")
    k = int(np.searchsorted(WINDOW_KNOTS, days)) - 1
    known = np.concatenate([np.zeros((len(totals), 1)), totals], axis=1)
    share = (days - WINDOW_KNOTS[k]) / (WINDOW_KNOTS[k + 1] - WINDOW_KNOTS[k])
    return known[:, k] + share * (known[:, k + 1] - known[:, k])


def uncertain_safety_stock(service_level, lead_time, lead_time_std, expected, upper):
    """Safety stock from the calibrated 95% demand estimate instead of a normal formula.

    `expected` and `upper` hold totals for 7, 14, 30 and 60 days. Below seven days the gap
    shrinks with the square root of time. Other service levels scale the gap by z.
    """
    gap = np.maximum(upper - expected, 0)
    if lead_time < WINDOW_KNOTS[1]:
        demand_gap = gap[:, 0] * np.sqrt(lead_time / WINDOW_KNOTS[1])
    else:
        demand_gap = demand_over(lead_time, gap)
    z = service_factor(service_level)
    daily = demand_over(lead_time, expected) / lead_time
    return np.sqrt((demand_gap * z / service_factor(0.95)) ** 2 + (z * daily * lead_time_std) ** 2)


def order_quantity(position, reorder_at, batch):
    """Order up to reorder point plus one batch, but only once at or below the reorder point."""
    needed = np.ceil(reorder_at + np.maximum(batch, 1) - position)
    return np.where(np.asarray(position) <= reorder_at, np.maximum(needed, 0), 0)
