"""Idealized cross-platform arbitrage backtest.

For a matched pair, both prices are P(YES) of the SAME condition, so when they
disagree you can lock a profit: buy YES on the cheaper platform and NO on the
dearer one. Exactly one leg pays $1 at resolution, so the position is
outcome-independent and the locked profit is

    profit = |k_price - p_price| - round_trip_fees - 2 * exec_cost_per_leg

We enter once per pair, at the FIRST hourly bucket whose gap clears total cost,
and hold to resolution.

THIS IS AN UPPER BOUND / IDEALIZATION. It assumes simultaneous fills at the
recorded prices (Kalshi bid/ask mid; Polymarket series price), ignores
order-book depth and partial fills (the public data exposes no Polymarket book),
and ignores capital-time cost. `exec_cost_per_leg` is a crude knob to show how
fast the edge erodes under realistic slippage.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def simulate(df: pd.DataFrame, exec_cost_per_leg: float = 0.0) -> pd.DataFrame:
    """df needs columns: pair_id, market_type, bucket, spread, round_trip_cost.
    Returns one row per pair: entered (0/1), profit, entry_gap, entry_bucket."""
    rows = []
    for pid, g in df.sort_values(["pair_id", "bucket"]).groupby("pair_id"):
        total_cost = g["round_trip_cost"] + 2 * exec_cost_per_leg
        sig = g[g["spread"] > total_cost]
        mt = g["market_type"].iloc[0]
        if len(sig):
            f = sig.iloc[0]
            profit = float(f["spread"] - f["round_trip_cost"] - 2 * exec_cost_per_leg)
            rows.append({"pair_id": pid, "market_type": mt, "entered": 1,
                         "profit": profit, "entry_gap": float(f["spread"]),
                         "entry_bucket": int(f["bucket"])})
        else:
            rows.append({"pair_id": pid, "market_type": mt, "entered": 0,
                         "profit": 0.0, "entry_gap": np.nan, "entry_bucket": -1})
    return pd.DataFrame(rows)


def summarize(trades: pd.DataFrame) -> dict:
    ent = trades[trades["entered"] == 1]
    return {
        "pairs": int(len(trades)),
        "entered": int(len(ent)),
        "pct_entered": round(100 * len(ent) / len(trades), 1) if len(trades) else 0.0,
        "total_profit": float(ent["profit"].sum()),
        "mean_profit_per_entered": float(ent["profit"].mean()) if len(ent) else 0.0,
        "mean_profit_per_pair": float(trades["profit"].mean()) if len(trades) else 0.0,
        "median_profit_per_entered": float(ent["profit"].median()) if len(ent) else 0.0,
    }
