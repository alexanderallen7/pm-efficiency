"""Probe round 2: resolve the two open questions from probe.py.

  A. Kalshi candlestick retention: the /historical/ endpoint 404s for a market
     settled yesterday (still in the live set). Test the LIVE candlestick
     endpoint for a recent game, and the /historical/ endpoint for an OLDER
     settled market to see which serves resolved-market price history.
  B. Polymarket: find REAL game markets via the tag taxonomy (not title
     heuristics), inspect game metadata, and confirm prices-history retention.
"""
from __future__ import annotations

import sys
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.clients import KalshiClient, PolymarketClient  # noqa: E402
from src.util import to_unix  # noqa: E402

LEAGUES = ("nba", "nfl", "mlb", "nhl")


def hr(t: str) -> None:
    print("\n" + "=" * 70 + f"\n{t}\n" + "=" * 70)


def kalshi_candle_probe() -> None:
    k = KalshiClient()
    hr("A1  Kalshi LIVE candlesticks for a recently-settled MLS game")
    series, ticker = "KXMLSGAME", "KXMLSGAME-26MAY23LAGHOU-TIE"
    m = k.get_market(ticker)
    close_t = to_unix(m.get("close_time"))
    open_t = to_unix(m.get("open_time")) or (close_t - 7 * 24 * 3600)
    print(f"  {ticker} open={m.get('open_time')} close={m.get('close_time')}")
    for interval in (60, 1):
        try:
            c = k.candlesticks(series, ticker, open_t, close_t, interval)
            print(f"  live candlesticks interval={interval}m -> {len(c)}")
            if c:
                print(f"    sample: {c[len(c)//2]}")
                break
        except Exception as e:  # noqa: BLE001
            print(f"  live interval={interval}m FAILED: {e!r}")

    hr("A2  Kalshi /historical candlesticks for an OLDER settled market")
    older = "KXKNVBCUPADVANCE-26APR19AZANIJ-NIJ"
    mo = k.get_market(older)
    cl = to_unix(mo.get("close_time"))
    op = to_unix(mo.get("open_time")) or (cl - 14 * 24 * 3600)
    print(f"  {older} open={mo.get('open_time')} close={mo.get('close_time')}")
    try:
        c = k.historical_candlesticks(older, op, cl, 60)
        print(f"  historical candlesticks -> {len(c)}")
        if c:
            print(f"    sample: {c[len(c)//2]}")
    except Exception as e:  # noqa: BLE001
        print(f"  historical FAILED: {e!r}")
        try:
            c = k.candlesticks("KXKNVBCUPADVANCE", older, op, cl, 60)
            print(f"  (fallback) live candlesticks -> {len(c)}")
            if c:
                print(f"    sample: {c[len(c)//2]}")
        except Exception as e2:  # noqa: BLE001
            print(f"  live fallback FAILED: {e2!r}")


def poly_sports_probe() -> None:
    p = PolymarketClient()
    hr("B1  Polymarket tag taxonomy (find league tags)")
    try:
        tags = list(islice(p.gamma.get("/tags", {"limit": 100}) or [], 0, None))
        if isinstance(tags, dict):
            tags = tags.get("data", [])
    except Exception as e:  # noqa: BLE001
        print(f"  /tags FAILED: {e!r}")
        tags = []
    league_tags = {}
    for t in tags:
        label = str(t.get("label", "")).lower()
        slug = str(t.get("slug", "")).lower()
        for lg in LEAGUES:
            if lg == label or lg == slug:
                league_tags[lg] = t
    print(f"  total tags pulled: {len(tags)}")
    for lg, t in league_tags.items():
        print(f"    {lg.upper()}: id={t.get('id')} slug={t.get('slug')} label={t.get('label')}")
    if not league_tags:
        # show a sample so we can see the shape
        print("  no exact league tags; sample tags:")
        for t in tags[:20]:
            print(f"    id={t.get('id')} slug={t.get('slug')} label={t.get('label')}")

    hr("B2  Polymarket game markets via tag filter")
    sample_tok = None
    for lg, t in league_tags.items():
        tag_id = t.get("id")
        for variant in ({"tag_id": tag_id, "closed": "true"},
                        {"tag_id": tag_id, "related_tags": "true", "closed": "true"}):
            try:
                mkts = list(islice(p.list_markets(**variant, limit=100), 60))
            except Exception as e:  # noqa: BLE001
                print(f"    {lg} {variant}: FAILED {e!r}")
                continue
            games = [m for m in mkts if m.get("gameStartTime")]
            print(f"    {lg.upper()} filter={variant}: {len(mkts)} markets, "
                  f"{len(games)} with gameStartTime")
            for m in games[:4]:
                toks = p.parse_token_ids(m)
                print(f"        slug={m.get('slug')!r} game={m.get('gameStartTime')} "
                      f"outcomes={p.parse_outcomes(m)} tokens={len(toks)} "
                      f"sportsMarketType={m.get('sportsMarketType')}")
                if toks and sample_tok is None:
                    sample_tok = (m.get("slug"), toks[0])
            if games:
                break

    hr("B3  Polymarket prices-history for a game token")
    if not sample_tok:
        print("  no game market with tokens found.")
        return
    slug, tok = sample_tok
    print(f"  slug={slug!r} token={tok[:18]}...")
    for kw in ({"interval": "max", "fidelity": 60}, {"fidelity": 60}):
        try:
            hist = p.prices_history(tok, **kw)
            print(f"  prices-history {kw} -> {len(hist)} points")
            if hist:
                print(f"    first={hist[0]} mid={hist[len(hist)//2]} last={hist[-1]}")
                break
        except Exception as e:  # noqa: BLE001
            print(f"  prices-history {kw} FAILED: {e!r}")


if __name__ == "__main__":
    kalshi_candle_probe()
    poly_sports_probe()
    hr("PROBE 2 COMPLETE")
