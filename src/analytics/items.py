"""Product-level website files: demand history, forecasts and simulated stock per store."""

import numpy as np

from src.forecasting.evaluation import ALL, product_index, sum_over_stores
from src.forecasting.features import WINDOWS_AHEAD, FeatureBuilder
from src.optimization.classification import demand_variation

HISTORY_WEEKS = 16
TOTALS = [0, 1, 2, 3]
WEEKS = [WINDOWS_AHEAD.index(w) for w in [(1, 7)] + [(7 * k + 1, 7 * k + 7) for k in range(1, 8)]]


def _rounded(values: np.ndarray, digits: int = 1) -> list:
    return np.round(values.astype("float64"), digits).tolist()


def _whole(values: np.ndarray) -> list:
    return np.rint(values).astype("int64").tolist()


def item_measures(builder: FeatureBuilder, stock: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Measures that can be summed over stores."""
    sales, price = builder.panel.sales, builder.panel.price
    last = builder.panel.last_day
    year = sales[:, -364:]
    year_price = np.nan_to_num(price[:, last - 363 : last + 1])
    return {
        "daily": sales[:, -91:],
        "last28": sales[:, -28:].sum(axis=1),
        "previous84": sales[:, -112:-28].sum(axis=1),
        "revenue": (year * year_price).sum(axis=1),
        "weekly": year.reshape(len(sales), 52, 7).sum(axis=2),
        "onHand": stock["on_hand"],
        "onOrder": stock["on_order"],
    }


def scope_file(
    items: list[str],
    price: np.ndarray,
    m: dict[str, np.ndarray],
    point: np.ndarray,
    ranges: np.ndarray,
    has_stock: bool,
) -> dict:
    windows = np.stack([point[:, a - 1 : b].sum(axis=1) for a, b in WINDOWS_AHEAD], axis=1)
    # The expected value is a mean and the range comes from quantiles, so on very sparse
    # products the mean can fall just outside. Widen the range rather than hide it.
    lower = np.minimum(ranges[..., 0], windows)
    upper = np.maximum(ranges[..., -1], windows)
    sold = m["daily"] > 0
    since = np.where(sold.any(axis=1), sold[:, ::-1].argmax(axis=1), 91)
    variation = demand_variation(m["weekly"])
    result = {
        "item": items,
        "price": _rounded(price, 2),
        "mean91": _rounded(m["daily"].mean(axis=1), 4),
        "std91": _rounded(m["daily"].std(axis=1), 4),
        "last28": _whole(m["last28"]),
        "previous84": _whole(m["previous84"]),
        "daysSinceSale": _whole(since),
        "revenue": _whole(m["revenue"]),
        "variation": [None if np.isinf(v) else round(float(v), 3) for v in variation],
        "history": _whole(m["weekly"][:, -HISTORY_WEEKS:]),
        "expected": _rounded(windows[:, TOTALS], 2),
        "lower": _rounded(lower[:, TOTALS]),
        "upper": _rounded(upper[:, TOTALS]),
        # Demand should stay at or below these levels 50%, 80% and 90% of the time.
        "p50": _rounded(ranges[:, TOTALS, 1]),
        "p80": _rounded(ranges[:, TOTALS, 2]),
        "p90": _rounded(ranges[:, TOTALS, 3]),
        "weekExpected": _rounded(windows[:, WEEKS]),
        "weekLower": _rounded(lower[:, WEEKS]),
        "weekUpper": _rounded(upper[:, WEEKS]),
    }
    if has_stock:
        result |= {"onHand": _whole(m["onHand"]), "onOrder": _whole(m["onOrder"])}
    return result


def build_scopes(
    builder: FeatureBuilder,
    point: np.ndarray,
    item_ranges: np.ndarray,
    product_ranges: np.ndarray,
    stock: dict[str, np.ndarray],
) -> dict[str, dict]:
    series = builder.panel.series
    measures = item_measures(builder, stock)
    price = np.nan_to_num(builder.panel.price[:, builder.panel.last_day])
    scopes = {}
    for store in np.unique(series["store_id"].to_numpy(dtype=str)):
        rows = np.flatnonzero((series["store_id"] == store).to_numpy())
        scopes[store] = scope_file(
            series["item_id"].iloc[rows].tolist(),
            price[rows],
            {k: v[rows] for k, v in measures.items()},
            point[rows],
            item_ranges[rows],
            has_stock=True,
        )
    items, codes = product_index(builder)
    counts = np.bincount(codes)
    summed = {k: sum_over_stores(v, codes) for k, v in measures.items()}
    scopes[ALL] = scope_file(
        items.tolist(),
        sum_over_stores(price, codes) / counts,
        summed,
        sum_over_stores(point, codes),
        product_ranges,
        has_stock=False,
    )
    return scopes
