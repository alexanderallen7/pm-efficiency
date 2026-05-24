"""Fetch price histories for liquid matched pairs into price_point.

Usage: python scripts/fetch_prices.py [--liquidity 5000] [--limit N] [--offline]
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
    ap.add_argument("--liquidity", type=float, default=price_ingest.LIQUIDITY_MIN)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    conn = storage.connect()
    t0 = time.time()
    stats = price_ingest.ingest_prices(conn, liquidity_min=args.liquidity,
                                       offline=args.offline, limit=args.limit)
    stats["secs"] = round(time.time() - t0, 1)
    print("\nDONE:", stats)
    pts = conn.execute("SELECT platform, COUNT(*) n, COUNT(DISTINCT market_ref) m "
                       "FROM price_point GROUP BY platform").fetchall()
    for r in pts:
        print(f"  {r['platform']}: {r['n']} points across {r['m']} markets")


if __name__ == "__main__":
    main()
