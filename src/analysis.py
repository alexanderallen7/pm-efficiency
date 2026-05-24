"""Phase 1 analysis: cross-platform spread distribution, convergence toward
resolution, and a fee-aware tradeability verdict.

Reads the SQL-built `aligned_bucket` table. Honest framing baked in:
  * Kalshi price is the bid/ask MID; buckets with a wide Kalshi quote
    (no real two-sided market) are filtered out via k_quote_width.
  * Tradeability accounts for round-trip FEES on both platforms but NOT the full
    bid/ask execution cost on Polymarket (prices-history gives no book), so the
    "ever tradeable" figure is an UPPER BOUND on real opportunities.
"""
from __future__ import annotations

import datetime as dt

import matplotlib
import numpy as np
import pandas as pd

from . import config

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

MAX_QUOTE_WIDTH = 0.15   # drop Kalshi buckets wider than this (no real market)
CONV_BINS = [0, 1, 3, 6, 12, 24, 48, 168, 1e9]
CONV_LABELS = ["0-1h", "1-3h", "3-6h", "6-12h", "12-24h", "1-2d", "2-7d", "7d+"]


def load(conn) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT * FROM aligned_bucket", conn)
    ends = pd.read_sql_query("SELECT pair_id, t_end FROM pair_end", conn)
    df = df.merge(ends, on="pair_id", how="left")
    df["hours_to_res"] = (df["t_end"] - df["bucket"]) / 3600.0
    return df


def _poly_rate(game_date: str) -> float:
    try:
        d = dt.date.fromisoformat(game_date)
    except (TypeError, ValueError):
        return config.POLY_SPORTS_TAKER_RATE
    return config.POLY_SPORTS_TAKER_RATE if d >= config.POLY_SPORTS_FEE_START else 0.0


def add_fee_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    pk, pp = df["k_price"], df["p_price"]
    k_fee = config.KALSHI_TAKER_RATE * pk * (1 - pk)
    poly_rate = df["game_date"].map(_poly_rate)
    p_fee = poly_rate * pp * (1 - pp)
    df["round_trip_cost"] = k_fee + p_fee
    df["tradeable"] = df["spread"] > df["round_trip_cost"]
    df["net_edge"] = df["spread"] - df["round_trip_cost"]
    return df


def quality_filter(df: pd.DataFrame) -> pd.DataFrame:
    m = (df["k_quote_width"].fillna(1.0) <= MAX_QUOTE_WIDTH) & \
        (df["k_price"].between(0, 1)) & (df["p_price"].between(0, 1))
    return df[m]


def spread_stats(df: pd.DataFrame, by: str | None = None) -> pd.DataFrame:
    def agg(g):
        return pd.Series({
            "buckets": len(g), "pairs": g["pair_id"].nunique(),
            "mean_spread": g["spread"].mean(), "median_spread": g["spread"].median(),
            "p90": g["spread"].quantile(0.90), "p99": g["spread"].quantile(0.99),
        })
    if by:
        return df.groupby(by).apply(agg, include_groups=False).reset_index()
    return agg(df).to_frame().T


def convergence(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["ttr_bin"] = pd.cut(d["hours_to_res"], bins=CONV_BINS, labels=CONV_LABELS, right=False)
    out = d.groupby("ttr_bin", observed=True)["spread"].agg(
        ["count", "mean", "median"]).reset_index()
    return out


def tradeability(df: pd.DataFrame) -> pd.DataFrame:
    def agg(g):
        per_pair = g.groupby("pair_id")["tradeable"].any()
        dur = g[g["tradeable"]].groupby("pair_id").size()  # hours tradeable
        return pd.Series({
            "pairs": g["pair_id"].nunique(),
            "pairs_ever_tradeable": int(per_pair.sum()),
            "pct_ever_tradeable": round(100 * per_pair.mean(), 1),
            "median_tradeable_hours": float(dur.median()) if len(dur) else 0.0,
            "mean_net_edge_when_tradeable":
                float(g.loc[g["tradeable"], "net_edge"].mean()) if g["tradeable"].any() else 0.0,
        })
    rows = [agg(g).rename(t) for t, g in df.groupby("market_type")]
    overall = agg(df).rename("ALL")
    return pd.concat(rows + [overall], axis=1).T.reset_index(names="market_type")


# --------------------------------------------------------------------------- #
# Plots
# --------------------------------------------------------------------------- #
def plot_spread_distribution(df: pd.DataFrame, path):
    fig, ax = plt.subplots(figsize=(8, 5))
    for t in ("moneyline", "spread", "total"):
        s = df.loc[df["market_type"] == t, "spread"]
        if len(s):
            ax.hist(s, bins=np.linspace(0, 0.2, 41), alpha=0.5, label=f"{t} (n={len(s)})",
                    density=True)
    ax.set_xlabel("|Kalshi − Polymarket| price (probability)")
    ax.set_ylabel("density")
    ax.set_title("Cross-platform spread distribution (quality-filtered, liquid pairs)")
    ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=120); plt.close(fig)


def plot_convergence(df: pd.DataFrame, path):
    conv = convergence(df)
    fig, ax = plt.subplots(figsize=(8, 5))
    order = [l for l in CONV_LABELS if l in set(conv["ttr_bin"])]
    conv = conv.set_index("ttr_bin").loc[order].reset_index()
    ax.plot(conv["ttr_bin"], conv["mean"], "o-", label="mean")
    ax.plot(conv["ttr_bin"], conv["median"], "s--", label="median")
    ax.set_xlabel("time to resolution (closer →)")
    ax.set_ylabel("cross-platform spread")
    ax.set_title("Spread vs. time to resolution")
    ax.invert_xaxis(); ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=120); plt.close(fig)


def plot_example_path(conn, df: pd.DataFrame, path):
    ml = df[df["market_type"] == "moneyline"]
    if ml.empty:
        return None
    pid = ml["pair_id"].value_counts().idxmax()
    g = df[df["pair_id"] == pid].sort_values("bucket")
    meta = conn.execute(
        "SELECT league, game_date, side_label, kalshi_ticker, poly_slug "
        "FROM matched_pair WHERE pair_id=?", (int(pid),)).fetchone()
    x = (g["bucket"] - g["bucket"].min()) / 3600.0
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(x, g["k_price"], label="Kalshi (mid)")
    ax.plot(x, g["p_price"], label="Polymarket")
    ax.set_xlabel("hours since first common observation")
    ax.set_ylabel("P(YES)")
    title = f"{meta[0]} {meta[1]} — {meta[2]}" if meta else f"pair {pid}"
    ax.set_title(f"Example matched pair: {title}")
    ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=120); plt.close(fig)
    return meta
