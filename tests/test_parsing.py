from src import parsing


def test_series_whitelist():
    assert parsing.kalshi_series_info("KXNBAGAME") == ("NBA", "moneyline")
    assert parsing.kalshi_series_info("KXMLBSPREAD") == ("MLB", "spread")
    assert parsing.kalshi_series_info("KXNHLTOTAL") == ("NHL", "total")
    # Excluded: halves/quarters, first-5-innings, team totals, series-level, spring training.
    for s in ("KXNBA1HSPREAD", "KXNBA2QTOTAL", "KXMLBF5TOTAL", "KXNBATEAMTOTAL",
              "KXNBASERIESSPREAD", "KXMLBSTGAME", "KXNBAGAME7"):
        assert parsing.kalshi_series_info(s) is None


def test_date_code():
    assert parsing.parse_date_code("26MAY23NYKCLE") == "2026-05-23"
    assert parsing.parse_date_code("26APR141835AZBAL") == "2026-04-14"
    assert parsing.parse_date_code("garbage") is None


def test_kalshi_ticker_mlb_has_time():
    pt = parsing.parse_kalshi_ticker("KXMLBGAME-26APR141835AZBAL-AZ", "MLB")
    assert pt["date"] == "2026-04-14"
    assert pt["time"] == "1835"
    assert pt["team_blob"] == "AZBAL"
    assert pt["tail"] == "AZ"


def test_kalshi_ticker_nba_no_time():
    pt = parsing.parse_kalshi_ticker("KXNBAGAME-26MAY23NYKCLE-NYK", "NBA")
    assert pt["date"] == "2026-05-23"
    assert pt["time"] is None
    assert pt["tail"] == "NYK"


def test_split_team_line():
    assert parsing.split_team_line("NYK26") == ("NYK", 26.0)
    assert parsing.split_team_line("CLE") == ("CLE", None)
    assert parsing.split_team_line("243") == (None, 243.0)


def test_line_from_text():
    assert parsing.parse_line_from_text("Over 243.5 points scored") == 243.5
    assert parsing.parse_line_from_text("Diamondbacks wins by over 5.5 runs") == 5.5
    assert parsing.parse_line_from_text(None) is None


def test_poly_market_type():
    assert parsing.poly_market_type("moneyline") == "moneyline"
    assert parsing.poly_market_type("spreads") == "spread"
    assert parsing.poly_market_type("totals") == "total"
    for x in ("first_half_spreads", "first_half_moneyline", "rebounds", "nrfi", None):
        assert parsing.poly_market_type(x) is None


def test_poly_slug():
    s = parsing.parse_poly_slug("nba-cle-nyk-2026-05-21-spread-home-14pt5")
    assert s == {"league": "NBA", "away": "cle", "home": "nyk", "date": "2026-05-21"}
    assert parsing.parse_poly_slug("not-a-game") is None


def test_teams_from_vs():
    assert parsing.teams_from_vs("New York Mets vs. Miami Marlins: O/U 7.5") == \
        ["New York Mets", "Miami Marlins"]
    assert parsing.teams_from_vs("Game 3: New York at Cleveland Winner?") == \
        ["New York", "Cleveland"]
