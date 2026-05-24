"""Data-availability probe. Run ONCE online to validate the core assumptions
before building the matcher/analysis:

  1. Kalshi exposes sports series and settled sports markets without auth.
  2. Kalshi historical candlesticks are RETAINED for settled markets.
  3. Polymarket Gamma returns sports markets with usable clobTokenIds + metadata.
  4. Polymarket CLOB prices-history is RETAINED for CLOSED markets.
  5. There is plausible same-game overlap between the two platforms.

Prints a human-readable report; writes nothing to the DB.
"""
from __future__ import annotations

import sys
import time
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.clients import KalshiClient, PolymarketClient  # noqa: E402
from src.util import to_unix  # noqa: E402

SPORT_HINTS = ("nba", "nfl", "mlb", "nhl", "soccer", "football", "basketball",
               "baseball", "hockey", "game", "vs", " v ")


def hr(title: str) -> None:
    print("\n" + "=" * 70 + f"\n{title}\n" + "=" * 70)


def probe_kalshi() -> None:
    k = KalshiClient()
    hr("KALSHI 1/3  sports series discovery (GET /series?category=Sports)")
    try:
        series = k.list_series(category="Sports")
    except Exception as e:  # noqa: BLE001
        print(f"  FAILED: {e!r}")
        return
    print(f"  sports series found: {len(series)}")
    for s in series[:25]:
        print(f"    {s.get('ticker'):<16} {s.get('title')}")
    if not series:
        return

    hr("KALSHI 2/3  recently-settled sports markets (bounded scan)")
    settled_sample = None
    for s in series[:25]:
        st = s.get("ticker")
        try:
            mkts = list(islice(k.list_markets(series_ticker=st, status="settled",
                                              limit=50), 50))
        except Exception as e:  # noqa: BLE001
            print(f"    {st}: error {e!r}")
            continue
        if mkts:
            print(f"    {st}: >={len(mkts)} settled; e.g. "
                  f"{mkts[0].get('ticker')} result={mkts[0].get('result')!r} "
                  f"close={mkts[0].get('close_time')}")
            # Prefer a game-winner ("GAME") market as the representative sample.
            if settled_sample is None or ("GAME" in st and "GAME" not in settled_sample[0]):
                settled_sample = (st, mkts[0])
    if not settled_sample:
        print("  no settled sports markets found via series scan.")
        return

    hr("KALSHI 3/3  historical candlestick retention for a settled market")
    st, m = settled_sample
    ticker = m.get("ticker")
    close_t = to_unix(m.get("close_time")) or int(time.time())
    start = close_t - 14 * 24 * 3600
    print(f"  market={ticker} window={start}..{close_t} interval=60m")
    try:
        candles = k.historical_candlesticks(ticker, start, close_t, 60)
        print(f"  historical candlesticks returned: {len(candles)}")
        if candles:
            c = candles[len(candles) // 2]
            print(f"    sample candle: {c}")
        else:
            # Fall back to the live-candlestick endpoint.
            candles2 = k.candlesticks(st, ticker, start, close_t, 60)
            print(f"  (historical empty) live-endpoint candlesticks: {len(candles2)}")
            if candles2:
                print(f"    sample candle: {candles2[len(candles2)//2]}")
    except Exception as e:  # noqa: BLE001
        print(f"  candlestick fetch FAILED: {e!r}")


def probe_polymarket() -> None:
    p = PolymarketClient()
    hr("POLYMARKET 1/2  closed markets + sports metadata + clobTokenIds")
    sample = None
    try:
        # Recent closed markets first; bounded so we don't walk the whole history.
        markets = list(islice(
            p.list_markets(closed="true", limit=500, order="endDate", ascending="false"),
            2000))
    except Exception as e:  # noqa: BLE001
        print(f"  FAILED listing markets: {e!r}")
        return
    print(f"  closed markets sampled (recent-first): {len(markets)}")
    sporty = [m for m in markets
              if any(h in (str(m.get("question", "")) + str(m.get("slug", ""))).lower()
                     for h in SPORT_HINTS)]
    print(f"  of those, look sports-like by title/slug: {len(sporty)}")
    for m in sporty[:8]:
        toks = p.parse_token_ids(m)
        print(f"    slug={m.get('slug')!r}")
        print(f"        question={m.get('question')!r}")
        print(f"        outcomes={p.parse_outcomes(m)} closed={m.get('closed')} "
              f"conditionId={str(m.get('conditionId'))[:12]}... tokens={len(toks)}")
        print(f"        startDate={m.get('startDate')} endDate={m.get('endDate')} "
              f"gameStartTime={m.get('gameStartTime')}")
        if toks and sample is None:
            sample = m

    # Show which metadata fields exist on a sports-like market (for the matcher).
    if sporty:
        keys = sorted(sporty[0].keys())
        print(f"\n  available fields on a sports-like market object:\n    {keys}")

    hr("POLYMARKET 2/2  prices-history retention for a CLOSED market")
    if not sample:
        print("  no closed sports-like market with tokens found to test.")
        return
    toks = p.parse_token_ids(sample)
    tok = toks[0]
    print(f"  slug={sample.get('slug')!r} token={tok[:18]}...")
    try:
        hist = p.prices_history(tok, fidelity=60, interval="max")
        print(f"  prices-history points returned: {len(hist)}")
        if hist:
            print(f"    first={hist[0]} mid={hist[len(hist)//2]} last={hist[-1]}")
    except Exception as e:  # noqa: BLE001
        print(f"  prices-history fetch FAILED: {e!r}")


if __name__ == "__main__":
    probe_kalshi()
    probe_polymarket()
    hr("PROBE COMPLETE")
    print("Review: are historical prices retained on BOTH sides for resolved\n"
          "markets, and is there plausible same-game overlap? If yes -> matcher.")
