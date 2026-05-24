"""Minute-level price pull for lead-lag (Phase 2), scoped to liquid moneyline pairs.

Usage:
    python scripts/fetch_prices_minute.py [--window-hours 48] [--limit N] [--offline]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import price_ingest, storage  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-hours", type=int, default=48)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    conn = storage.connect()
    t0 = time.time()
    stats = price_ingest.ingest_prices_fine(
        conn, period_min=1, window_hours=args.window_hours,
        market_types=("moneyline",), offline=args.offline, limit=args.limit)
    stats["secs"] = round(time.time() - t0, 1)
    print("DONE:", stats)


if __name__ == "__main__":
    main()
