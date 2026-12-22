import numpy as np
import pytest

from src.optimization import classification, inventory
from src.simulation import policies

ASSUMED = policies.Assumptions(
    lead_time_days=7,
    lead_time_std=0,
    service_level=0.95,
    order_cost=5,
    unit_cost_share=0.7,
    holding_rate=0.25,
    stockout_penalty_share=0.1,
)


def test_formulas_match_textbook_values():
    # 10 a day, 7 days, std 3, lead time std 1: sqrt(7 x 9 + 100 x 1) = 12.767
    safety = inventory.safety_stock(0.95, 7, 1, 10, 3)
    assert safety == pytest.approx(1.644854 * 163**0.5, rel=1e-5)
    assert inventory.reorder_point(10, 7, 21) == 91
    assert inventory.economic_order_quantity(1000, 10, 2) == 100
    assert inventory.inventory_position(40, 25, 5) == 60


def test_formulas_handle_zero_demand_and_reject_bad_input():
    assert inventory.economic_order_quantity(0, 10, 2) == 0
    assert inventory.safety_stock(0.95, 7, 2, 0, 0) == 0
    with pytest.raises(ValueError, match="available"):
        inventory.inventory_position(-1, 0)
    with pytest.raises(ValueError, match="lead_time"):
        inventory.reorder_point(1, -7, 0)
    with pytest.raises(ValueError, match="holding cost"):
        inventory.economic_order_quantity(10, 5, 0)
    with pytest.raises(ValueError, match="service level"):
        inventory.safety_stock(1.0, 7, 2, 1, 1)


def test_order_only_at_or_below_the_reorder_point():
    quantity = inventory.order_quantity(np.array([21, 20, 5.5]), 20, 30)
    assert quantity.tolist() == [0, 30, 45]


def test_demand_is_interpolated_between_forecast_windows():
    totals = np.array([[7.0, 21, 53, 113]])
    assert [inventory.demand_over(d, totals)[0] for d in (3.5, 7, 10.5, 22, 60)] == [
        3.5,
        7,
        14,
        37,
        113,
    ]
    with pytest.raises(ValueError):
        inventory.demand_over(61, totals)


def test_uncertain_safety_stock_uses_the_calibrated_gap():
    expected, upper = np.array([[10.0, 20, 40, 80]]), np.array([[16.0, 29, 52, 97]])
    assert inventory.uncertain_safety_stock(0.95, 7, 0, expected, upper)[0] == pytest.approx(6)
    assert inventory.uncertain_safety_stock(0.95, 14, 0, expected, upper)[0] == pytest.approx(9)
    assert inventory.uncertain_safety_stock(0.99, 7, 0, expected, upper)[0] > 6


def test_cost_based_service_level_balances_holding_against_stockouts():
    # Holding 2 x 10 = 20 a cycle-year against 1 x 180 of avoided stockouts: 180 / 200.
    level = inventory.cost_based_service_level(np.array([180.0, 1e9, 0]), 10, 2, 1)
    assert level.tolist() == [0.9, 0.999, 0.5]


def test_abc_xyz_classes():
    revenue = np.array([5.0, 700, 100, 0, 150, 45])
    # Shares ranked above each: 700 -> 0, 150 -> .70, 100 -> .85, 45 -> .95, 5 -> .995
    assert classification.abc_classes(revenue, (0.8, 0.95)).tolist() == [
        "C",
        "A",
        "B",
        "C",
        "A",
        "C",
    ]
    assert set(classification.abc_classes(np.zeros(3), (0.8, 0.95))) == {"C"}
    variation = classification.demand_variation(np.array([[5.0, 5, 5], [0, 5, 10], [0, 0, 0]]))
    assert classification.xyz_classes(variation, (0.5, 1)).tolist() == ["X", "Y", "Z"]


def test_simulation_conserves_units_and_respects_lead_time():
    demand = np.full((1, 21), 4.0)
    result = policies.simulate(
        demand, np.full((1, 3), 28.0), np.full((1, 3), 12.0), np.array([30.0]), np.full((1, 21), 7)
    )
    # Day 0 closes at 26, at or below 28, so 14 units are ordered and land after day 7 closes.
    assert result["ordered"][0, 0] == 14
    # Without that order stock would run 26, 22, ... 2, then 0 with two units lost on day 7.
    assert result["stock"][0, :8].tolist() == [26, 22, 18, 14, 10, 6, 2, 14]
    assert result["lost"][0, 7] == 2
    received = result["ordered"].sum() - result["on_order"][0]
    sold = demand.sum() - result["lost"].sum()
    assert 30 + received - sold == result["stock"][0, -1]


def test_costs_match_hand_calculation():
    days = policies.WARM_UP_DAYS + 2
    demand, price = np.full((1, days), 5.0), np.full((1, days), 10.0)
    stock, lost, ordered = np.zeros((1, days)), np.zeros((1, days)), np.zeros((1, days))
    stock[0, -2:], lost[0, -1], ordered[0, -1] = [100, 50], 2, 30
    lost[0, 0] = ordered[0, 0] = 999  # inside the warm-up, so not counted
    total = policies.costs(
        {"stock": stock, "lost": lost, "ordered": ordered}, demand, price, ASSUMED
    )
    assert total["holdingCost"] == pytest.approx(150 * 7 * 0.25 / 365)
    assert total["orderingCost"] == 5
    assert total["stockoutCost"] == pytest.approx(2 * 3 + 2 * 1)
    assert total["fillRate"] == 0.8 and total["lostSales"] == 20
    assert total["grossProfit"] == pytest.approx(8 * 3)


def test_policies_agree_when_the_future_looks_like_the_past():
    past = np.full((1, 91), 2.0)
    flat = np.array([[14.0, 28, 60, 120]])
    levels = [
        policies.policy_levels(p, past, flat, flat, np.array([4.0]), ASSUMED)
        for p in policies.POLICIES
    ]
    for reorder_at, batch in levels:
        assert reorder_at[0] == pytest.approx(14)
        assert batch[0] == pytest.approx((2 * 730 * 5 / 0.7) ** 0.5)


def test_risk_levels_and_signals():
    from src.optimization import risk

    rules = risk.RiskRules(90, 7, 90, 1.0)
    expected = np.tile([[14.0, 28, 60, 120]], (6, 1))
    expected[5] = 0
    upper = expected + np.array([6.0, 8, 12, 18])
    on_hand = np.array([0.0, 10, 18, 30, 400, 3])
    on_order = np.array([50.0, 0, 0, 0, 0, 0])
    result = risk.assess_stock(on_hand, on_order, expected, upper, np.full(6, 4.0), ASSUMED, rules)
    # Empty shelf, too little for lead time, at reorder point (20), reorder in 5 days, plenty, idle.
    assert [risk.LEVELS[i] for i in result["level"]] == [
        "Critical",
        "Critical",
        "High",
        "Medium",
        "Low",
        "Low",
    ]
    assert result["excess"].tolist() == [0, 0, 0, 0, 220, 3]
    assert (result["quantity"] > 0).tolist() == [False, True, True, False, False, False]

    signals = risk.demand_signals(
        np.array([0, 20, 100, 56, 1]),
        np.array([0, 180, 180, 168, 3]),
        np.array([0, 2, 2.5, 2, 0.05]),
        np.array([0, 1.4, 1.6, 1.4, 0.2]),
        np.array([91, 0, 0, 0, 9]),
        rules,
    )
    assert signals.tolist() == ["No recent sales", "Falling", "Rising", "", "Slow"]
