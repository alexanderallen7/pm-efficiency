"""Discover sports markets on both platforms and land them in SQLite.

This stage stores MARKET METADATA only (not price history). Price-history
ingestion happens after the matched set is validated. Everything is cached, so
re-running is free and offline-reproducible.
"""
from __future__ import annotations

import time
from itertools import islice

from . import config, parsing, storage
from .clients import KalshiClient, PolymarketClient
from .util import to_unix

POLY_TAGS = {"NBA": 745, "MLB": 100381, "NHL": 899, "NFL": 450}


def ingest_kalshi(conn, window_days: int = 30, *, offline: bool = False) -> int:
    k = KalshiClient(offline=offline)
    # Anchor to a fixed as-of date (not time.time()) so the request params and
    # cache keys are stable across runs -> reproducible offline.
    min_close = config.as_of_unix() - window_days * 86400
    n = 0
    for series, (league, mtype) in parsing.KALSHI_SERIES.items():
        try:
            markets = k.list_markets(series_ticker=series, status="settled",
                                     min_close_ts=min_close)
            for m in markets:
                storage.upsert_market(
                    conn, platform="kalshi", native_id=m.get("ticker"), raw=m,
                    event_id=m.get("event_ticker"), title=m.get("title"),
                    league=league, market_type=mtype, status=m.get("status"),
                    result=m.get("result"), close_time=to_unix(m.get("close_time")),
                    price_ref=m.get("ticker"))
                n += 1
        except Exception as e:  # noqa: BLE001
            print(f"  kalshi {series}: {e!r}")
    conn.commit()
    return n


def ingest_polymarket(conn, window_days: int = 30, *, offline: bool = False) -> int:
    p = PolymarketClient(offline=offline)
    cutoff_iso = time.strftime("%Y-%m-%d", time.gmtime(config.as_of_unix() - window_days * 86400))
    n = 0
    for league, tid in POLY_TAGS.items():
        try:
            events = p.list_events(tag_id=tid, closed="true",
                                   order="startDate", ascending="false")
            stale_streak = 0
            for ev in islice(events, 6000):
                ev_dates = [parsing.parse_poly_slug(m.get("slug"))
                            for m in (ev.get("markets") or [])]
                ev_dates = [d["date"] for d in ev_dates if d]
                # Events are newest-first; stop once we've left the window.
                if ev_dates and max(ev_dates) < cutoff_iso:
                    stale_streak += 1
                    if stale_streak > 50:
                        break
                    continue
                stale_streak = 0
                for m in (ev.get("markets") or []):
                    mtype = parsing.poly_market_type(m.get("sportsMarketType"))
                    if not mtype:
                        continue
                    sl = parsing.parse_poly_slug(m.get("slug"))
                    if not sl or sl["date"] < cutoff_iso:
                        continue
                    storage.upsert_market(
                        conn, platform="polymarket", native_id=str(m.get("id")), raw=m,
                        event_id=str(ev.get("id")), title=m.get("question"),
                        slug=m.get("slug"), league=league, market_type=mtype,
                        status="closed" if m.get("closed") else "open",
                        game_time=to_unix(m.get("gameStartTime")))
                    n += 1
        except Exception as e:  # noqa: BLE001
            print(f"  polymarket {league}: {e!r}")
    conn.commit()
    return n
