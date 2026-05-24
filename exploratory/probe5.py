"""Probe round 5: learn the exact market structures needed to build extractors
for moneyline + spread + total on BOTH platforms.

A. Kalshi: list sports series per league; identify single-game winner / spread /
   total series; pull a recent settled sample of each and dump the fields the
   matcher needs (ticker, title, yes_sub_title, no_sub_title, result, times).
B. Polymarket: from recent closed events per league, classify markets into
   moneyline / spread / total by slug+question and dump the line-bearing fields.
"""
from __future__ import annotations

import sys
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.clients import KalshiClient, PolymarketClient  # noqa: E402

POLY_TAGS = {"nba": 745, "mlb": 100381, "nhl": 899}
KALSHI_LEAGUE_PREFIX = {"nba": "KXNBA", "mlb": "KXMLB", "nhl": "KXNHL", "nfl": "KXNFL"}
SPREAD_TOTAL_HINTS = ("SPREAD", "TOTAL", "GAME")


def hr(t: str) -> None:
    print("\n" + "=" * 70 + f"\n{t}\n" + "=" * 70)


def kalshi_side() -> None:
    k = KalshiClient()
    series = k.list_series(category="Sports")
    by_ticker = {s.get("ticker"): s for s in series}
    hr("A1  Kalshi candidate game/spread/total series by league (ticker -> title)")
    candidates: dict[str, list[str]] = {}
    for lg, pref in KALSHI_LEAGUE_PREFIX.items():
        rows = [(t, s.get("title")) for t, s in by_ticker.items()
                if t and t.startswith(pref)
                and any(h in t for h in SPREAD_TOTAL_HINTS)]
        candidates[lg] = [t for t, _ in rows]
        print(f"\n  {lg.upper()}:")
        for t, title in sorted(rows):
            print(f"    {t:<26} {title}")

    hr("A2  Kalshi recent settled sample per candidate series")
    for lg, tickers in candidates.items():
        for st in tickers:
            try:
                mkts = list(islice(k.list_markets(series_ticker=st, status="settled",
                                                  limit=30), 6))
            except Exception as e:  # noqa: BLE001
                print(f"  {st}: error {e!r}")
                continue
            if not mkts:
                continue
            print(f"\n  {st} ({lg.upper()}): {len(mkts)} sampled")
            for m in mkts[:4]:
                print(f"    ticker={m.get('ticker')!r}")
                print(f"        title={m.get('title')!r}")
                print(f"        yes_sub={m.get('yes_sub_title')!r} "
                      f"no_sub={m.get('no_sub_title')!r}")
                print(f"        result={m.get('result')!r} "
                      f"open={m.get('open_time')} close={m.get('close_time')} "
                      f"event={m.get('event_ticker')!r}")


def classify_poly(m: dict) -> str:
    s = (str(m.get("slug", "")) + " " + str(m.get("question", ""))).lower()
    if "spread" in s or "handicap" in s or "cover" in s:
        return "spread"
    if "total" in s or "over/under" in s or "o/u" in s or " over " in s:
        return "total"
    return "moneyline?"


def poly_side() -> None:
    p = PolymarketClient()
    hr("B  Polymarket recent closed markets per league, classified")
    for lg, tid in POLY_TAGS.items():
        try:
            evs = list(islice(p.list_events(
                tag_id=tid, closed="true", order="startDate", ascending="false",
                limit=100), 30))
        except Exception as e:  # noqa: BLE001
            print(f"  {lg.upper()} events FAILED: {e!r}")
            continue
        buckets: dict[str, list[dict]] = {"moneyline?": [], "spread": [], "total": []}
        for ev in evs:
            for m in (ev.get("markets") or []):
                buckets[classify_poly(m)].append(m)
        print(f"\n  {lg.upper()}: moneyline?={len(buckets['moneyline?'])} "
              f"spread={len(buckets['spread'])} total={len(buckets['total'])}")
        for kind in ("spread", "total", "moneyline?"):
            for m in buckets[kind][:2]:
                print(f"    [{kind}] slug={m.get('slug')!r}")
                print(f"        question={m.get('question')!r} "
                      f"outcomes={p.parse_outcomes(m)}")
                print(f"        line={m.get('line')!r} "
                      f"groupItemTitle={m.get('groupItemTitle')!r} "
                      f"sportsMarketType={m.get('sportsMarketType')!r} "
                      f"gameStartTime={m.get('gameStartTime')!r}")


if __name__ == "__main__":
    kalshi_side()
    poly_side()
    hr("PROBE 5 COMPLETE")
