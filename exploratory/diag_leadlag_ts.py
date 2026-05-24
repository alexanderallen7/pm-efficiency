"""Diagnostic: is the moneyline 'Kalshi leads +1 min' a timestamp-convention
artifact? Kalshi bars are minute-END labeled; Polymarket is ~1s instantaneous.

Re-derive the aggregate cross-correlation lead under three treatments:
  (a) as-is
  (b) Kalshi ts -= 30   (treat bar as mid-minute)
  (c) Kalshi ts -= 60   (treat bar as as-of start)
  (d) BOTH resampled to clean minute buckets: last obs in [m, m+60), labeled m.

If the lead moves with the shift / vanishes under (d), it's an artifact.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import leadlag  # noqa: E402

KSRC, PSRC = "kalshi_candlestick_1m", "poly_prices_history_1m"


def series(c, ref, src):
    return [(r[0], r[1]) for r in c.execute(
        "SELECT ts, price FROM price_point WHERE market_ref=? AND source=? ORDER BY ts", (ref, src))]


def minute_bucket(s):
    """[(ts,price)] -> last obs per minute bucket floor(ts/60)*60."""
    if not s:
        return s
    df = pd.DataFrame(s, columns=["ts", "p"])
    df["m"] = (df["ts"] // 60) * 60
    g = df.groupby("m")["p"].last()
    return list(zip(g.index.tolist(), g.tolist()))


def agg_lead(c, pairs, transform):
    best = []
    for r in pairs:
        ks = series(c, r["kalshi_ref"], KSRC)
        ps = series(c, r["poly_ref"], PSRC)
        ks, ps = transform(ks, ps)
        a = leadlag.align_returns(ks, ps)
        if not a or a["n"] < 60 or a["k_density"] < 0.02 or a["p_density"] < 0.02:
            continue
        _, _, bl, _ = leadlag.cross_correlation(a["kr"], a["pr"], 5)
        if bl is not None:
            best.append(bl)
    best = np.array(best)
    return len(best), np.median(best), float(np.mean(best > 0)), float(np.mean(best < 0))


def main():
    c = sqlite3.connect("data/pm.db"); c.row_factory = sqlite3.Row
    pairs = c.execute("SELECT * FROM matched_pair WHERE market_type='moneyline'").fetchall()[:300]

    treatments = {
        "(a) as-is":            lambda k, p: (k, p),
        "(b) kalshi-30s":       lambda k, p: ([(t - 30, v) for t, v in k], p),
        "(c) kalshi-60s":       lambda k, p: ([(t - 60, v) for t, v in k], p),
        "(d) minute-bucketed":  lambda k, p: (minute_bucket(k), minute_bucket(p)),
    }
    print(f"{'treatment':<22}{'n':>5}{'median_lag':>12}{'%K_leads':>10}{'%P_leads':>10}")
    for name, tf in treatments.items():
        n, med, kl, pl = agg_lead(c, pairs, tf)
        print(f"{name:<22}{n:>5}{med:>12.1f}{kl:>10.0%}{pl:>10.0%}")


if __name__ == "__main__":
    main()
