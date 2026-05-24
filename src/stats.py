"""Small statistics helpers: bootstrap confidence intervals.

Used to put intervals (not just point estimates) on the headline numbers. The
clustered variant resamples whole groups (e.g. matched pairs) so it respects the
within-pair correlation of hourly buckets rather than treating them as i.i.d.
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd


def bootstrap_ci(values, stat_fn: Callable = np.median, n_boot: int = 2000,
                 ci: float = 95.0, seed: int = 0) -> tuple[float, float, float]:
    """(point, lo, hi) for stat_fn over an i.i.d. sample, via the percentile bootstrap."""
    a = np.asarray(values, float)
    a = a[np.isfinite(a)]
    n = len(a)
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    boots = np.array([stat_fn(a[rng.integers(0, n, n)]) for _ in range(n_boot)])
    lo, hi = np.percentile(boots, [(100 - ci) / 2, (100 + ci) / 2])
    return float(stat_fn(a)), float(lo), float(hi)


def cluster_bootstrap_ci(df: pd.DataFrame, group_col: str, value_col: str,
                         stat_fn: Callable = np.median, n_boot: int = 2000,
                         ci: float = 95.0, seed: int = 0) -> tuple[float, float, float]:
    """(point, lo, hi) for stat_fn over a clustered sample: resample whole groups."""
    groups = [g[value_col].to_numpy() for _, g in df.groupby(group_col)]
    G = len(groups)
    if G == 0:
        return float("nan"), float("nan"), float("nan")
    point = float(stat_fn(df[value_col].to_numpy()))
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        pick = rng.integers(0, G, G)
        boots.append(stat_fn(np.concatenate([groups[i] for i in pick])))
    lo, hi = np.percentile(boots, [(100 - ci) / 2, (100 + ci) / 2])
    return point, float(lo), float(hi)
