"""Central configuration: paths, API hosts, and the fee model.

Fee assumptions live here and nowhere else so a reviewer can change one number
and re-run the whole study. Every rate below is sourced and dated; see README.
"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "pm.db"
ARTIFACTS_DIR = ROOT / "artifacts"

for _d in (DATA_DIR, CACHE_DIR, ARTIFACTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# API hosts (all public, read-only, no auth required for the endpoints we use)
# ---------------------------------------------------------------------------
# Data-collection anchor. The study covers a fixed window ending here, NOT a
# rolling "now" window — so query params (and therefore cache keys) are stable
# and the pipeline reproduces deterministically from cache. Bump only to extend
# the dataset (which requires a fresh online `make data`).
AS_OF_DATE = _dt.date(2026, 5, 24)


def as_of_unix() -> int:
    return int(_dt.datetime(AS_OF_DATE.year, AS_OF_DATE.month, AS_OF_DATE.day,
                            tzinfo=_dt.timezone.utc).timestamp())


KALSHI_BASE = "https://api.elections.kalshi.com/trade-api/v2"
POLY_GAMMA_BASE = "https://gamma-api.polymarket.com"
POLY_CLOB_BASE = "https://clob.polymarket.com"

# Be a polite client.
USER_AGENT = "pm-efficiency-study/0.1 (research; contact: alexander.c.allen@vanderbilt.edu)"
REQUEST_TIMEOUT = 30
REQUEST_PAUSE_S = 0.25  # min spacing between live calls

# ---------------------------------------------------------------------------
# Fee model
# ---------------------------------------------------------------------------
# Both platforms use the same functional form for the per-share trading fee:
#
#     fee_per_share(p) = rate * p * (1 - p)        [dollars per share]
#
# which peaks at p = 0.50 and decays toward the 0/1 price extremes. This shared
# shape is convenient: the only difference between platforms is the coefficient
# and (for Polymarket) an effective-date cutoff.
#
# Sources (see README for links, fetched 2026-05-24):
#   Kalshi  : taker coeff 0.07, maker 0.0175. round_up(0.07 * C * P * (1-P)).
#             Standard sports games use the general schedule; some championship /
#             special markets carry different coefficients (override per-market).
#   Polymarket sports: taker coeff 0.03, makers always free. Sports taker fees
#             took effect 2026-03-30 — BEFORE that date sports trading was
#             zero-fee, so the fee model is date-aware.
KALSHI_TAKER_RATE = 0.07
KALSHI_MAKER_RATE = 0.0175

POLY_SPORTS_TAKER_RATE = 0.03
POLY_MAKER_RATE = 0.0
POLY_SPORTS_FEE_START = _dt.date(2026, 3, 30)


def _pq(p: float) -> float:
    """p*(1-p), clamped to a valid probability."""
    p = min(max(p, 0.0), 1.0)
    return p * (1.0 - p)


def kalshi_fee_per_share(p: float, taker: bool = True) -> float:
    """Kalshi per-share fee in dollars at price ``p`` (probability, 0-1).

    This is the continuous form. Kalshi rounds the *order-level* fee up to the
    next cent; we model the per-share rate and note the rounding in the README,
    since per-share rounding is negligible at the sizes relevant to an edge test.
    """
    rate = KALSHI_TAKER_RATE if taker else KALSHI_MAKER_RATE
    return rate * _pq(p)


def polymarket_fee_per_share(p: float, when: _dt.date | None = None, taker: bool = True) -> float:
    """Polymarket sports per-share fee in dollars at price ``p``.

    Zero before ``POLY_SPORTS_FEE_START``; makers are always free.
    ``when`` is the trade date; defaults to "today" (post-cutoff regime).
    """
    if not taker:
        return POLY_MAKER_RATE * _pq(p)
    when = when or _dt.date.today()
    if when < POLY_SPORTS_FEE_START:
        return 0.0
    return POLY_SPORTS_TAKER_RATE * _pq(p)


def round_trip_cost(p_kalshi: float, p_poly: float, when: _dt.date | None = None,
                    taker: bool = True) -> float:
    """Cost in dollars/share to capture a cross-platform gap.

    Capturing a gap means one taker leg on each platform (buy cheap side here,
    sell/buy opposite side there). We charge a taker fee on each leg evaluated
    at that platform's own price. This is the threshold a measured spread must
    exceed to be called *tradeable*.
    """
    return (kalshi_fee_per_share(p_kalshi, taker=taker)
            + polymarket_fee_per_share(p_poly, when=when, taker=taker))
