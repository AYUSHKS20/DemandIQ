"""ABC-XYZ classes: revenue importance and demand stability."""

import numpy as np


def abc_classes(revenue: np.ndarray, edges: tuple[float, float]) -> np.ndarray:
    """A products bring in the first 80% of revenue by default, B the next 15%, C the rest."""
    if not 0 < edges[0] < edges[1] < 1:
        raise ValueError("ABC thresholds must increase between 0 and 1")
    total = revenue.sum()
    if total <= 0:
        return np.full(len(revenue), "C")
    order = np.argsort(-revenue, kind="stable")
    # Revenue share ranked above each product, so the top product is always an A.
    before = np.empty(len(revenue))
    before[order] = (np.cumsum(revenue[order]) - revenue[order]) / total
    classes = np.where(before < edges[0], "A", np.where(before < edges[1], "B", "C"))
    return np.where(revenue > 0, classes, "C")


def demand_variation(weekly: np.ndarray) -> np.ndarray:
    """Coefficient of variation of weekly demand; infinite when nothing was sold."""
    mean = weekly.mean(axis=1)
    return np.divide(weekly.std(axis=1), mean, out=np.full(len(mean), np.inf), where=mean > 0)


def xyz_classes(variation: np.ndarray, edges: tuple[float, float]) -> np.ndarray:
    if not 0 < edges[0] < edges[1]:
        raise ValueError("XYZ thresholds must increase from 0")
    return np.where(variation <= edges[0], "X", np.where(variation <= edges[1], "Y", "Z"))
