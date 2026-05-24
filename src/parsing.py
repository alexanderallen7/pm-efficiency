"""Pure parsing helpers for both platforms (no I/O, unit-tested in tests/).

The precision filter lives here: only the exact full-game Kalshi series and the
exact Polymarket sportsMarketTypes below are accepted. Everything else (halves,
quarters, MLB first-5-innings, team totals, player props, playoff-series-level
markets, spring training) is rejected by returning None.
"""
from __future__ import annotations

import re

# --- Kalshi: exact full-game series whitelist -> (league, market_type) --------
KALSHI_SERIES = {
    "KXNBAGAME": ("NBA", "moneyline"), "KXNBASPREAD": ("NBA", "spread"), "KXNBATOTAL": ("NBA", "total"),
    "KXMLBGAME": ("MLB", "moneyline"), "KXMLBSPREAD": ("MLB", "spread"), "KXMLBTOTAL": ("MLB", "total"),
    "KXNHLGAME": ("NHL", "moneyline"), "KXNHLSPREAD": ("NHL", "spread"), "KXNHLTOTAL": ("NHL", "total"),
    "KXNFLGAME": ("NFL", "moneyline"), "KXNFLSPREAD": ("NFL", "spread"), "KXNFLTOTAL": ("NFL", "total"),
}

# --- Polymarket: exact full-game sportsMarketType whitelist -------------------
POLY_TYPES = {"moneyline": "moneyline", "spreads": "spread", "totals": "total"}

_MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
           "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}

_DATE_CODE = re.compile(r"^(\d{2})([A-Z]{3})(\d{2})")
_TAIL = re.compile(r"^([A-Za-z]+)?(\d+)?$")
_NUM = re.compile(r"(\d+(?:\.\d+)?)")
_POLY_SLUG = re.compile(r"^(nba|nfl|mlb|nhl)-([a-z0-9]+)-([a-z0-9]+)-(\d{4}-\d{2}-\d{2})")


def kalshi_series_info(series_ticker: str) -> tuple[str, str] | None:
    """(league, market_type) for a whitelisted full-game series, else None."""
    return KALSHI_SERIES.get(series_ticker)


def parse_date_code(blob: str) -> str | None:
    """'26MAY23...' -> '2026-05-23' (the game-day label Kalshi uses in tickers)."""
    m = _DATE_CODE.match(blob)
    if not m:
        return None
    yy, mon, dd = m.group(1), m.group(2), m.group(3)
    mm = _MONTHS.get(mon)
    if not mm:
        return None
    return f"20{yy}-{mm:02d}-{int(dd):02d}"


def parse_kalshi_ticker(ticker: str, league: str) -> dict | None:
    """Split a Kalshi market ticker into date / optional time / team-blob / tail.

    e.g. 'KXMLBGAME-26MAY232210COLAZ-AZ' ->
         {date:'2026-05-23', time:'2210', team_blob:'COLAZ', tail:'AZ'}
         'KXNBAGAME-26MAY23NYKCLE-NYK' ->
         {date:'2026-05-23', time:None, team_blob:'NYKCLE', tail:'NYK'}
    """
    parts = ticker.split("-")
    if len(parts) < 3:
        return None
    mid, tail = parts[1], parts[-1]
    date = parse_date_code(mid)
    if not date:
        return None
    rest = mid[7:]  # after YYMONDD
    time = None
    if len(rest) >= 4 and rest[:4].isdigit():
        time, rest = rest[:4], rest[4:]
    return {"date": date, "time": time, "team_blob": rest, "tail": tail}


def split_team_line(tail: str) -> tuple[str | None, float | None]:
    """Outcome-code tail -> (team_code, line_int). 'NYK26'->('NYK',26.0);
    'CLE'->('CLE',None); '243'->(None,243.0)."""
    m = _TAIL.match(tail or "")
    if not m:
        return None, None
    team = m.group(1)
    num = m.group(2)
    return (team or None), (float(num) if num is not None else None)


def parse_line_from_text(text: str | None) -> float | None:
    """First numeric (incl. decimal) in a yes_sub_title. 'Over 243.5 points'->243.5."""
    if not text:
        return None
    m = _NUM.search(text)
    return float(m.group(1)) if m else None


def poly_market_type(sports_market_type: str | None) -> str | None:
    if not sports_market_type:
        return None
    return POLY_TYPES.get(str(sports_market_type).strip().lower())


def parse_poly_slug(slug: str | None) -> dict | None:
    """'nba-cle-nyk-2026-05-21-spread-home-14pt5' ->
       {league:'NBA', away:'cle', home:'nyk', date:'2026-05-21'}."""
    if not slug:
        return None
    m = _POLY_SLUG.match(slug.lower())
    if not m:
        return None
    return {"league": m.group(1).upper(), "away": m.group(2),
            "home": m.group(3), "date": m.group(4)}


def teams_from_vs(text: str | None) -> list[str]:
    """'New York Mets vs. Miami Marlins: O/U 7.5' -> ['New York Mets','Miami Marlins'].
    Also handles 'X at Y' and a trailing ': ...' clause."""
    if not text:
        return []
    head = re.sub(r"^game\s*\d+\s*:\s*", "", text, flags=re.I)  # drop "Game 3: "
    head = head.split(":")[0]                                    # drop ": Total Points"
    # drop trailing market-noise ("Winner?", "Total Runs", "Total Points", ...)
    head = re.sub(r"\b(winner|total\s+(points|runs|goals)|total)\b.*$", "", head, flags=re.I)
    parts = re.split(r"\s+(?:vs\.?|v\.?|at)\s+", head, flags=re.I)
    return [p.strip(" .?") for p in parts if p.strip(" .?")][:2]
