"""Calibration helpers (Phase 4): Brier score, reliability curve, ECE.

A forecast p for a binary outcome y in {0,1} is well-calibrated if, among all
forecasts near p, the event occurs about p of the time. Brier score is the mean
squared error of the probability forecast (lower = better); the reliability
curve and Expected Calibration Error (ECE) describe *where* a platform is over-
or under-confident. Pure functions, unit-tested in tests/test_calibration.py.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def brier_score(p, y) -> float:
    p = np.asarray(p, float)
    y = np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def reliability_curve(p, y, n_bins: int = 10) -> pd.DataFrame:
    """Equal-width bins over [0,1]; per bin: mean forecast, observed freq, count."""
    p = np.asarray(p, float)
    y = np.asarray(y, float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, n_bins - 1)
    rows = []
    for b in range(n_bins):
        m = idx == b
        if not m.any():
            continue
        rows.append({"bin_lo": edges[b], "bin_hi": edges[b + 1],
                     "mean_pred": float(p[m].mean()),
                     "obs_freq": float(y[m].mean()),
                     "count": int(m.sum())})
    return pd.DataFrame(rows)


def ece(p, y, n_bins: int = 10) -> float:
    """Expected Calibration Error: count-weighted mean |mean_pred - obs_freq|."""
    rc = reliability_curve(p, y, n_bins)
    if rc.empty:
        return float("nan")
    w = rc["count"] / rc["count"].sum()
    return float((w * (rc["mean_pred"] - rc["obs_freq"]).abs()).sum())
