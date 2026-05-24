"""Independent audit of matched_pair rows.

The matcher keys teams off Kalshi TICKER CODES and Polymarket OUTCOME NAMES.
This audit re-derives the game identity from DIFFERENT fields — the Polymarket
SLUG abbreviations and the Kalshi event-ticker team-BLOB + slug date — and
cross-checks league / date / teams / line on every pair. Any disagreement is a
real matching error (not just a tautology of the key).
"""
from __future__ import annotations

import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import parsing, teams  # noqa: E402

DB = Path(__file__).resolve().parent.parent / "data" / "pm.db"
_PT = re.compile(r"-(\d+)pt(\d+)")


def slug_line(slug: str) -> float | None:
    m = _PT.search(slug or "")
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def kalshi_blob_teams(ticker: str, league: str) -> frozenset | None:
    pt = parsing.parse_kalshi_ticker(ticker, league)
    if not pt:
        return None
    blob = "".join(c for c in pt["team_blob"] if c.isalpha())
    found = set()
    for i in range(2, len(blob) - 1):
        a, b = teams.normalize(league, blob[:i]), teams.normalize(league, blob[i:])
        if a and b and a != b:
            found.add(frozenset((a, b)))
    return next(iter(found)) if len(found) == 1 else None


def main() -> None:
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    rows = c.execute("SELECT * FROM matched_pair").fetchall()
    print(f"auditing {len(rows)} matched pairs\n")

    errors = []
    unresolved = Counter()
    checked = Counter()
    games = set()

    for r in rows:
        league = r["league"]
        ktick = r["kalshi_ticker"]
        slug = r["poly_slug"] or ""
        sl = parsing.parse_poly_slug(slug)

        # league agreement (slug prefix vs stored)
        if sl and sl["league"] != league:
            errors.append(("league", r["pair_id"], league, sl["league"], ktick, slug))
            continue

        # date agreement: Kalshi ticker date vs Polymarket slug date vs stored
        kdate = (parsing.parse_kalshi_ticker(ktick, league) or {}).get("date")
        if sl and kdate and (kdate != sl["date"] or kdate != r["game_date"]):
            errors.append(("date", r["pair_id"], kdate, sl["date"], ktick, slug))
            continue

        # teams: Kalshi blob vs Polymarket slug abbreviations (both independent
        # of the fields the matcher actually keyed on)
        kteams = kalshi_blob_teams(ktick, league)
        pteams = None
        if sl:
            a, b = teams.normalize(league, sl["away"]), teams.normalize(league, sl["home"])
            if a and b and a != b:
                pteams = frozenset((a, b))
        if kteams and pteams:
            checked["teams"] += 1
            if kteams != pteams:
                errors.append(("teams", r["pair_id"], "".join(sorted(kteams)),
                               "".join(sorted(pteams)), ktick, slug))
                continue
            games.add((league, r["game_date"], kteams))
        else:
            unresolved["teams"] += 1

        # line: stored line vs the line embedded in the Polymarket slug
        if r["market_type"] in ("spread", "total"):
            sline = slug_line(slug)
            if sline is not None:
                checked["line"] += 1
                if abs(sline - (r["line"] or -1)) > 1e-9:
                    errors.append(("line", r["pair_id"], r["line"], sline, ktick, slug))
            else:
                unresolved["line"] += 1

    print(f"cross-checked teams on {checked['teams']} pairs, line on {checked['line']} pairs")
    print(f"unresolved (audit couldn't independently parse): {dict(unresolved)}")
    print(f"distinct games represented: {len(games)}")
    print(f"\nERRORS: {len(errors)}")
    for e in errors[:40]:
        print("  ", e)

    # coverage summary
    print("\ncoverage:")
    for r in c.execute("SELECT league, market_type, COUNT(*) n, COUNT(DISTINCT game_date) d "
                       "FROM matched_pair GROUP BY league, market_type ORDER BY league, market_type"):
        print(f"   {r['league']:<4} {r['market_type']:<10} pairs={r['n']:<6} game-days={r['d']}")


if __name__ == "__main__":
    main()
