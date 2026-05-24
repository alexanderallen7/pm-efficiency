"""Lead-lag analysis helpers (Phase 2).

Given two minute-sampled price series for the same event, measure which platform
tends to move FIRST via (a) cross-correlation of returns and (b) bidirectional
Granger causality.

Sign convention (used everywhere): a positive lag means KALSHI LEADS
(Kalshi's return at t lines up with Polymarket's return at t+lag); negative lag
means POLYMARKET LEADS.

Honest hazards (see README Phase 2 limitations):
  * Forward-filling onto a common grid makes a sparser-updating series look like
    it lags. We report each platform's update density so this is visible.
  * Granger causality is predictive precedence, NOT true causation.
  * Minute bars still blur sub-minute discovery; this bounds resolvable leads.
  * 700 pairs => multiple testing; we report distributions, not one p-value.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def align_returns(k_series: list[tuple], p_series: list[tuple], freq_s: int = 60):
    """Two [(ts, price)] lists -> aligned minute grid of forward-filled prices
    and their first-difference returns over the overlapping window.

    Returns dict or None if the overlap is too short / degenerate.
    """
    if not k_series or not p_series:
        return None

    def _to_minute(s):
        # Symmetric convention: last observation within each minute bucket,
        # labeled by the bucket start (floor to 60s). CRITICAL — without this,
        # mixing Kalshi's minute-END bars with Polymarket's ~1s ticks on a raw
        # grid manufactures a spurious ~1-min lead (see scripts/diag_leadlag_ts.py).
        d = {}
        for t, v in sorted(s):
            d[(int(t) // freq_s) * freq_s] = float(v)   # later obs overwrite earlier
        return pd.Series(d).sort_index()

    ks = _to_minute(k_series)
    ps = _to_minute(p_series)
    lo = max(ks.index.min(), ps.index.min())
    hi = min(ks.index.max(), ps.index.max())
    if hi - lo < 30 * freq_s:                      # need >= 30 min overlap
        return None
    grid = np.arange(lo, hi + 1, freq_s)
    kg = ks.reindex(ks.index.union(grid)).ffill().reindex(grid)
    pg = ps.reindex(ps.index.union(grid)).ffill().reindex(grid)
    if kg.isna().any() or pg.isna().any():
        return None
    k = kg.to_numpy()
    p = pg.to_numpy()
    kr = np.diff(k)
    pr = np.diff(p)
    # density: fraction of grid steps where each platform's price changed
    return {
        "grid": grid, "k": k, "p": p, "kr": kr, "pr": pr,
        "k_density": float(np.mean(kr != 0)) if len(kr) else 0.0,
        "p_density": float(np.mean(pr != 0)) if len(pr) else 0.0,
        "n": len(kr),
    }


def cross_correlation(kr: np.ndarray, pr: np.ndarray, max_lag: int = 10):
    """corr(kr[t], pr[t+lag]) for lag in [-max_lag, max_lag].

    Returns (lags, corrs, best_lag, best_corr). best_lag>0 => Kalshi leads.
    """
    kr = np.asarray(kr, float)
    pr = np.asarray(pr, float)
    lags = list(range(-max_lag, max_lag + 1))
    corrs = []
    for lag in lags:
        if lag >= 0:
            a, b = kr[: len(kr) - lag], pr[lag:]
        else:
            a, b = kr[-lag:], pr[: len(pr) + lag]
        if len(a) < 10 or np.std(a) == 0 or np.std(b) == 0:
            corrs.append(np.nan)
        else:
            corrs.append(float(np.corrcoef(a, b)[0, 1]))
    corrs = np.array(corrs)
    if np.all(np.isnan(corrs)):
        return lags, corrs, None, None
    bi = int(np.nanargmax(corrs))
    return lags, corrs, lags[bi], float(corrs[bi])


def granger_pvalues(kr: np.ndarray, pr: np.ndarray, maxlag: int = 5):
    """Min Granger p-value over lags 1..maxlag in each direction.

    Returns (p_poly_leads, p_kalshi_leads):
      p_poly_leads   = p-value that Polymarket returns Granger-cause Kalshi's
      p_kalshi_leads = p-value that Kalshi returns Granger-cause Polymarket's
    Lower = stronger evidence that platform leads. None if the test fails.
    """
    from statsmodels.tsa.stattools import grangercausalitytests

    def _min_p(y, x):
        try:
            data = np.column_stack([y, x])
            res = grangercausalitytests(data, maxlag=maxlag, verbose=False)
            return min(res[l][0]["ssr_ftest"][1] for l in res)
        except Exception:  # noqa: BLE001
            return None

    # grangercausalitytests(data[:, [y, x]]) tests whether x causes y
    return _min_p(kr, pr), _min_p(pr, kr)


def classify(p_poly_leads, p_kalshi_leads, alpha: float = 0.05) -> str:
    pl = p_poly_leads is not None and p_poly_leads < alpha
    kl = p_kalshi_leads is not None and p_kalshi_leads < alpha
    if kl and not pl:
        return "kalshi_leads"
    if pl and not kl:
        return "poly_leads"
    if kl and pl:
        return "bidirectional"
    return "none"
