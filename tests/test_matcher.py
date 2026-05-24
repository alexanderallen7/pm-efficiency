"""Matcher tests built from real API shapes seen during probing.

These assert PRECISION: correct pairs match, and near-miss / excluded markets
do NOT produce pairs.
"""
import json

from src import matcher


# --- Kalshi raw-market fixtures ------------------------------------------------
def k_moneyline_event():
    return [
        {"ticker": "KXNBAGAME-26MAY23NYKCLE-NYK", "event_ticker": "KXNBAGAME-26MAY23NYKCLE",
         "title": "Game 3: New York at Cleveland Winner?", "yes_sub_title": "New York",
         "close_time": "2026-05-24T02:47:09Z", "result": "yes", "status": "settled"},
        {"ticker": "KXNBAGAME-26MAY23NYKCLE-CLE", "event_ticker": "KXNBAGAME-26MAY23NYKCLE",
         "title": "Game 3: New York at Cleveland Winner?", "yes_sub_title": "Cleveland",
         "close_time": "2026-05-24T02:47:09Z", "result": "no", "status": "settled"},
    ]


def k_spread_market():
    return [{"ticker": "KXNBASPREAD-26MAY23NYKCLE-NYK14", "event_ticker": "KXNBASPREAD-26MAY23NYKCLE",
             "title": "New York wins by over 14.5 points?",
             "yes_sub_title": "New York wins by over 14.5 points",
             "close_time": "2026-05-24T02:53:29Z", "result": "no", "status": "settled"}]


def k_total_market():
    return [{"ticker": "KXNBATOTAL-26MAY23NYKCLE-215", "event_ticker": "KXNBATOTAL-26MAY23NYKCLE",
             "title": "Game 3: New York at Cleveland: Total Points",
             "yes_sub_title": "Over 215.5 points scored",
             "close_time": "2026-05-24T02:53:18Z", "result": "no", "status": "settled"}]


# --- Polymarket raw-market fixtures -------------------------------------------
def p_market(slug, smt, outcomes, tokens, line=None, question=None, game="2026-05-24 00:00:00+00"):
    return {"id": "p-" + slug, "slug": slug, "sportsMarketType": smt,
            "question": question or "", "line": line, "gameStartTime": game,
            "outcomes": json.dumps(outcomes), "clobTokenIds": json.dumps(tokens)}


def p_moneyline():
    return p_market("nba-cle-nyk-2026-05-23", "moneyline", ["Cavaliers", "Knicks"],
                    ["tokCLE", "tokNYK"], question="Cavaliers vs. Knicks")


def p_spread():
    return p_market("nba-cle-nyk-2026-05-23-spread-away-14pt5", "spreads",
                    ["Knicks", "Cavaliers"], ["tokNYKcover", "tokCLEcover"],
                    line=-14.5, question="Spread: Knicks (-14.5)")


def p_total():
    return p_market("nba-cle-nyk-2026-05-23-total-215pt5", "totals", ["Over", "Under"],
                    ["tokOver", "tokUnder"], line=215.5,
                    question="Cavaliers vs. Knicks: O/U 215.5")


# --- Tests --------------------------------------------------------------------
def test_moneyline_match_dedupes_to_one_side():
    k = matcher.kalshi_outcomes_from_markets(k_moneyline_event())
    p = matcher.poly_outcomes_from_market(p_moneyline())
    pairs = matcher.match(k, p)
    ml = [x for x in pairs if x.mtype == "moneyline"]
    assert len(ml) == 1
    pair = ml[0]
    assert pair.league == "NBA" and pair.date == "2026-05-23"
    assert pair.kalshi.teams == frozenset({"NYK", "CLE"})
    # the canonical kept side aligns the SAME team on both platforms
    assert pair.kalshi.side_label == pair.poly.side_label
    assert pair.confidence >= 0.99


def test_spread_match_line_and_polarity():
    k = matcher.kalshi_outcomes_from_markets(k_spread_market())
    p = matcher.poly_outcomes_from_market(p_spread())
    pairs = matcher.match(k, p)
    assert len(pairs) == 1
    pair = pairs[0]
    assert pair.mtype == "spread" and pair.line == 14.5
    assert pair.side_label == "NYK -14.5"
    assert pair.poly.price_ref == "tokNYKcover"  # favored (negative-line) side
    assert pair.kalshi.price_ref == "KXNBASPREAD-26MAY23NYKCLE-NYK14"


def test_total_match_picks_over_token():
    k = matcher.kalshi_outcomes_from_markets(k_total_market())
    p = matcher.poly_outcomes_from_market(p_total())
    pairs = matcher.match(k, p)
    assert len(pairs) == 1
    assert pairs[0].mtype == "total" and pairs[0].line == 215.5
    assert pairs[0].poly.price_ref == "tokOver"


def test_no_match_on_different_date():
    k = matcher.kalshi_outcomes_from_markets(k_moneyline_event())
    p = matcher.poly_outcomes_from_market(
        p_market("nba-cle-nyk-2026-05-22", "moneyline", ["Cavaliers", "Knicks"],
                 ["a", "b"], question="Cavaliers vs. Knicks"))
    assert matcher.match(k, p) == []


def test_no_match_on_different_teams():
    k = matcher.kalshi_outcomes_from_markets(k_moneyline_event())
    p = matcher.poly_outcomes_from_market(
        p_market("nba-bos-mia-2026-05-23", "moneyline", ["Celtics", "Heat"],
                 ["a", "b"], question="Celtics vs. Heat"))
    assert matcher.match(k, p) == []


def test_excluded_market_types_never_match():
    # Kalshi first-half spread series is not whitelisted; Polymarket first_half too.
    k = matcher.kalshi_outcomes_from_markets(
        [{"ticker": "KXNBA1HSPREAD-26MAY23NYKCLE-NYK7", "event_ticker": "KXNBA1HSPREAD-26MAY23NYKCLE",
          "title": "Will New York win the 1H by over 7.5 points?",
          "yes_sub_title": "New York wins the 1H by over 7.5 points",
          "close_time": "2026-05-24T02:57:16Z", "status": "settled"}])
    p = matcher.poly_outcomes_from_market(
        p_market("nba-cle-nyk-2026-05-23-1h-spread-home-7pt5", "first_half_spreads",
                 ["Knicks", "Cavaliers"], ["a", "b"], line=-7.5,
                 question="1H Spread: Knicks (-7.5)"))
    assert k == [] and p == []
    assert matcher.match(k, p) == []


def test_doubleheader_same_key_is_dropped_without_time():
    # Two same-team same-date games with no usable time -> ambiguous -> dropped.
    k = matcher.kalshi_outcomes_from_markets(
        [{"ticker": "KXMLBGAME-26MAY231915STLCIN-STL", "event_ticker": "KXMLBGAME-26MAY231915STLCIN",
          "title": "St. Louis vs Cincinnati Winner?", "yes_sub_title": "St. Louis",
          "close_time": None, "status": "settled"},
         {"ticker": "KXMLBGAME-26MAY231915STLCIN-CIN", "event_ticker": "KXMLBGAME-26MAY231915STLCIN",
          "title": "St. Louis vs Cincinnati Winner?", "yes_sub_title": "Cincinnati",
          "close_time": None, "status": "settled"},
         {"ticker": "KXMLBGAME-26MAY232215STLCIN-STL", "event_ticker": "KXMLBGAME-26MAY232215STLCIN",
          "title": "St. Louis vs Cincinnati Winner?", "yes_sub_title": "St. Louis",
          "close_time": None, "status": "settled"},
         {"ticker": "KXMLBGAME-26MAY232215STLCIN-CIN", "event_ticker": "KXMLBGAME-26MAY232215STLCIN",
          "title": "St. Louis vs Cincinnati Winner?", "yes_sub_title": "Cincinnati",
          "close_time": None, "status": "settled"}])
    p1 = matcher.poly_outcomes_from_market(
        p_market("mlb-stl-cin-2026-05-23", "moneyline", ["St. Louis Cardinals", "Cincinnati Reds"],
                 ["a", "b"], question="St. Louis Cardinals vs. Cincinnati Reds", game=None))
    p2 = matcher.poly_outcomes_from_market(
        p_market("mlb-stl-cin-2026-05-23-game-2", "moneyline",
                 ["St. Louis Cardinals", "Cincinnati Reds"], ["c", "d"],
                 question="St. Louis Cardinals vs. Cincinnati Reds", game=None))
    assert matcher.match(k, p1 + p2) == []
