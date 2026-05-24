"""Probe round 4: the go/no-go question — is Polymarket CLOB price history
retained for RECENT (2026), liquid sports game markets?

probe3 found 2024 game tokens returned 0 price points (predate liquid CLOB
sports trading). Here we pull the MOST RECENT closed events per league, pick
markets with real CLOB volume + a 2026 game date, and test prices-history.
"""
from __future__ import annotations

import sys
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.clients import PolymarketClient  # noqa: E402

TAGS = {"nba": 745, "mlb": 100381, "nhl": 899, "nfl": 450}


def hr(t: str) -> None:
    print("\n" + "=" * 70 + f"\n{t}\n" + "=" * 70)


def fnum(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def main() -> None:
    p = PolymarketClient()
    tested = 0
    for lg, tid in TAGS.items():
        hr(f"{lg.upper()}  most-recent closed events (order=startDate desc)")
        try:
            evs = list(islice(p.list_events(
                tag_id=tid, closed="true", order="startDate", ascending="false",
                limit=100), 60))
        except Exception as e:  # noqa: BLE001
            print(f"  events FAILED: {e!r}")
            continue
        # Flatten to candidate game markets with CLOB volume + a game time.
        cands = []
        for ev in evs:
            for m in (ev.get("markets") or []):
                if not m.get("gameStartTime"):
                    continue
                vol = fnum(m.get("volumeClob")) or fnum(m.get("volume"))
                toks = p.parse_token_ids(m)
                if toks and vol > 0:
                    cands.append((vol, ev.get("slug"), m, toks))
        cands.sort(reverse=True, key=lambda c: c[0])
        print(f"  candidate game markets w/ volume: {len(cands)}")
        for vol, evslug, m, toks in cands[:3]:
            print(f"    slug={m.get('slug')!r} game={m.get('gameStartTime')} "
                  f"volClob={vol:.0f} outcomes={p.parse_outcomes(m)}")
            for i, tok in enumerate(toks):
                hist = p.prices_history(tok, interval="max", fidelity=60)
                if not hist:
                    hist = p.prices_history(tok, fidelity=60)
                msg = f"      token[{i}] {tok[:16]}... -> {len(hist)} points"
                if hist:
                    msg += f"  first={hist[0]} last={hist[-1]}"
                print(msg)
            tested += 1
        if tested >= 6:
            break


if __name__ == "__main__":
    main()
    hr("PROBE 4 COMPLETE")
    print("If recent game tokens return non-empty price histories -> data layer\n"
          "is viable on BOTH platforms; proceed to the matcher.")
