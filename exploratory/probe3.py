"""Probe round 3: nail Polymarket sports/game discovery.

Tries, in order:
  1. Direct tag lookup by slug: GET /tags/slug/{league}
  2. Events endpoint filtered by tag: GET /events?tag_id=&closed=true
     (Polymarket models a game as an EVENT containing markets.)
  3. Markets endpoint filtered by tag: GET /markets?tag_id=&closed=true
Then pulls prices-history for one game-market token.
"""
from __future__ import annotations

import sys
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.clients import PolymarketClient  # noqa: E402

LEAGUES = ("nba", "nfl", "mlb", "nhl")


def hr(t: str) -> None:
    print("\n" + "=" * 70 + f"\n{t}\n" + "=" * 70)


def main() -> None:
    p = PolymarketClient()

    hr("1  direct tag lookup by slug  GET /tags/slug/{league}")
    tag_ids = {}
    for lg in LEAGUES:
        try:
            t = p.gamma.get(f"/tags/slug/{lg}")
            if isinstance(t, list):
                t = t[0] if t else {}
            tid = t.get("id")
            tag_ids[lg] = tid
            print(f"  {lg.upper()}: id={tid} label={t.get('label')} slug={t.get('slug')}")
        except Exception as e:  # noqa: BLE001
            print(f"  {lg.upper()}: FAILED {e!r}")

    hr("2  events by tag  GET /events?tag_id=&closed=true")
    sample = None
    for lg, tid in tag_ids.items():
        if not tid:
            continue
        try:
            evs = list(islice(p.list_events(tag_id=tid, closed="true", limit=100), 40))
        except Exception as e:  # noqa: BLE001
            print(f"  {lg.upper()} events FAILED: {e!r}")
            continue
        print(f"  {lg.upper()}: {len(evs)} closed events")
        for ev in evs[:5]:
            mkts = ev.get("markets") or []
            print(f"    event slug={ev.get('slug')!r} title={ev.get('title')!r} "
                  f"markets={len(mkts)}")
            for m in mkts[:3]:
                toks = p.parse_token_ids(m)
                print(f"        mkt slug={m.get('slug')!r} q={m.get('question')!r}")
                print(f"            outcomes={p.parse_outcomes(m)} "
                      f"gameStartTime={m.get('gameStartTime')} "
                      f"sportsMarketType={m.get('sportsMarketType')} tokens={len(toks)}")
                if toks and sample is None and m.get("gameStartTime"):
                    sample = (m.get("slug"), toks[0])
        if sample:
            break

    hr("3  markets by tag  GET /markets?tag_id=&closed=true (fallback)")
    if sample is None:
        for lg, tid in tag_ids.items():
            if not tid:
                continue
            try:
                mkts = list(islice(p.list_markets(tag_id=tid, closed="true", limit=100), 60))
            except Exception as e:  # noqa: BLE001
                print(f"  {lg.upper()} markets FAILED: {e!r}")
                continue
            games = [m for m in mkts if m.get("gameStartTime")]
            print(f"  {lg.upper()}: {len(mkts)} markets, {len(games)} with gameStartTime")
            for m in games[:4]:
                toks = p.parse_token_ids(m)
                print(f"    slug={m.get('slug')!r} game={m.get('gameStartTime')} "
                      f"outcomes={p.parse_outcomes(m)} type={m.get('sportsMarketType')}")
                if toks and sample is None:
                    sample = (m.get("slug"), toks[0])
            if games:
                break

    hr("4  prices-history for a game token")
    if not sample:
        print("  STILL no game market found. Need a different discovery path.")
        return
    slug, tok = sample
    print(f"  slug={slug!r} token={tok[:18]}...")
    hist = p.prices_history(tok, interval="max", fidelity=60)
    print(f"  prices-history -> {len(hist)} points")
    if hist:
        print(f"    first={hist[0]} mid={hist[len(hist)//2]} last={hist[-1]}")


if __name__ == "__main__":
    main()
    hr("PROBE 3 COMPLETE")
