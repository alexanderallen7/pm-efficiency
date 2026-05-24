"""Pull price history for the LIQUID matched pairs and land it in price_point.

Liquidity filter: Polymarket volumeClob >= threshold (default $5k). All moneyline
pairs pass (they're deeply liquid); thin alternate spread/total lines are skipped
so we don't analyze prices that never really traded. The threshold is explicit
and configurable here and documented in the README.

Kalshi prices come from the live candlestick endpoint as bid/ask in dollars; we
store the bid/ask mid as the comparable 0-1 probability. Polymarket prices come
from the CLOB prices-history endpoint already as 0-1.
"""
from __future__ import annotations

import json

from . import storage
from .clients import KalshiClient, PolymarketClient
from .util import to_unix

LIQUIDITY_MIN = 5000.0   # Polymarket volumeClob (USD)
PERIOD_MIN = 60          # hourly candlesticks / fidelity


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _dollars(node: dict | None, *keys) -> float | None:
    if not node:
        return None
    for k in keys:
        v = node.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return None


def _kalshi_rows(ticker: str, candles: list[dict],
                 source: str = "kalshi_candlestick") -> list[tuple]:
    rows = []
    for c in candles:
        ts = c.get("end_period_ts")
        if ts is None:
            continue
        bid = _dollars(c.get("yes_bid"), "close_dollars")
        ask = _dollars(c.get("yes_ask"), "close_dollars")
        if bid is not None and ask is not None:
            price = (bid + ask) / 2.0
        else:
            price = _dollars(c.get("price"), "close_dollars", "mean_dollars")
        if price is None:
            continue
        rows.append(("kalshi", ticker, int(ts), price, bid, ask,
                     _f(c.get("volume_fp")), _f(c.get("open_interest_fp")), source))
    return rows


def _poly_rows(token: str, hist: list[dict],
               source: str = "poly_prices_history") -> list[tuple]:
    rows = []
    for h in hist:
        t, p = h.get("t"), h.get("p")
        if t is None or p is None:
            continue
        rows.append(("polymarket", token, int(t), float(p), None, None,
                     None, None, source))
    return rows


def ingest_prices_fine(conn, *, period_min: int = 1, window_hours: int = 48,
                       liquidity_min: float = LIQUIDITY_MIN,
                       market_types: tuple[str, ...] = ("moneyline",),
                       offline: bool = False, limit: int | None = None) -> dict:
    """Minute-level pull for lead-lag, scoped to the given market types.

    Pulls a `window_hours` window ending at each market's close (where price
    discovery concentrates for a single game). Stored under distinct sources
    ('kalshi_candlestick_1m' / 'poly_prices_history_1m') so it coexists with the
    hourly Phase-1 series.
    """
    k = KalshiClient(offline=offline)
    p = PolymarketClient(offline=offline)
    ksrc, psrc = f"kalshi_candlestick_{period_min}m", f"poly_prices_history_{period_min}m"

    kraw = {r["native_id"]: json.loads(r["raw_json"])
            for r in conn.execute("SELECT native_id,raw_json FROM market WHERE platform='kalshi'")}
    praw = {r["native_id"]: json.loads(r["raw_json"])
            for r in conn.execute("SELECT native_id,raw_json FROM market WHERE platform='polymarket'")}

    qmarks = ",".join("?" for _ in market_types)
    pairs = conn.execute(
        f"SELECT * FROM matched_pair WHERE market_type IN ({qmarks})", market_types).fetchall()
    selected = []
    for r in pairs:
        pm = praw.get(r["poly_market_id"], {})
        if _f(pm.get("volumeClob") or pm.get("volumeNum") or pm.get("volume")) >= liquidity_min:
            selected.append(r)
    if limit:
        selected = selected[:limit]

    stats = {"selected": len(selected), "kalshi_pts": 0, "poly_pts": 0, "errors": 0}
    done_k, done_p = set(), set()
    win = window_hours * 3600

    for i, r in enumerate(selected, 1):
        ktick, ptok = r["kalshi_ref"], r["poly_ref"]
        km = kraw.get(r["kalshi_ticker"], {})
        end = to_unix(km.get("close_time"))
        open_t = to_unix(km.get("open_time"))
        if not end:
            continue
        start = max(open_t or (end - win), end - win)

        if ktick not in done_k:
            done_k.add(ktick)
            try:
                candles = k.candlesticks(ktick.split("-")[0], ktick, start, end, period_min)
                stats["kalshi_pts"] += storage.insert_price_points(conn, _kalshi_rows(ktick, candles, ksrc))
            except Exception as e:  # noqa: BLE001
                stats["errors"] += 1
                if stats["errors"] <= 10:
                    print(f"  kalshi {ktick}: {e!r}")

        if ptok not in done_p:
            done_p.add(ptok)
            try:
                hist = p.prices_history(ptok, start_ts=start, end_ts=end, fidelity=period_min)
                stats["poly_pts"] += storage.insert_price_points(conn, _poly_rows(ptok, hist, psrc))
            except Exception as e:  # noqa: BLE001
                stats["errors"] += 1
                if stats["errors"] <= 10:
                    print(f"  poly {ptok[:16]}: {e!r}")

        if i % 100 == 0:
            conn.commit()
            print(f"  ...{i}/{len(selected)}  k_pts={stats['kalshi_pts']} p_pts={stats['poly_pts']}", flush=True)

    conn.commit()
    return stats


def ingest_prices(conn, *, liquidity_min: float = LIQUIDITY_MIN,
                  offline: bool = False, limit: int | None = None) -> dict:
    k = KalshiClient(offline=offline)
    p = PolymarketClient(offline=offline)

    kraw = {r["native_id"]: json.loads(r["raw_json"])
            for r in conn.execute("SELECT native_id,raw_json FROM market WHERE platform='kalshi'")}
    praw = {r["native_id"]: json.loads(r["raw_json"])
            for r in conn.execute("SELECT native_id,raw_json FROM market WHERE platform='polymarket'")}

    pairs = conn.execute("SELECT * FROM matched_pair").fetchall()
    selected = []
    for r in pairs:
        pm = praw.get(r["poly_market_id"], {})
        pvol = _f(pm.get("volumeClob") or pm.get("volumeNum") or pm.get("volume"))
        if pvol >= liquidity_min:
            selected.append(r)
    if limit:
        selected = selected[:limit]

    stats = {"selected": len(selected), "kalshi_calls": 0, "poly_calls": 0,
             "kalshi_pts": 0, "poly_pts": 0, "errors": 0}
    done_k, done_p = set(), set()

    for i, r in enumerate(selected, 1):
        ktick = r["kalshi_ref"]
        ptok = r["poly_ref"]

        if ktick not in done_k:
            done_k.add(ktick)
            km = kraw.get(r["kalshi_ticker"], {})
            series = ktick.split("-")[0]
            start = to_unix(km.get("open_time"))
            end = to_unix(km.get("close_time"))
            if start and end:
                try:
                    candles = k.candlesticks(series, ktick, start, end, PERIOD_MIN)
                    rows = _kalshi_rows(ktick, candles)
                    stats["kalshi_pts"] += storage.insert_price_points(conn, rows)
                    stats["kalshi_calls"] += 1
                except Exception as e:  # noqa: BLE001
                    stats["errors"] += 1
                    if stats["errors"] <= 10:
                        print(f"  kalshi {ktick}: {e!r}")

        if ptok not in done_p:
            done_p.add(ptok)
            try:
                hist = p.prices_history(ptok, fidelity=PERIOD_MIN, interval="max")
                rows = _poly_rows(ptok, hist)
                stats["poly_pts"] += storage.insert_price_points(conn, rows)
                stats["poly_calls"] += 1
            except Exception as e:  # noqa: BLE001
                stats["errors"] += 1
                if stats["errors"] <= 10:
                    print(f"  poly {ptok[:16]}: {e!r}")

        if i % 200 == 0:
            conn.commit()
            print(f"  ...{i}/{len(selected)} pairs  "
                  f"k_pts={stats['kalshi_pts']} p_pts={stats['poly_pts']}", flush=True)

    conn.commit()
    return stats
