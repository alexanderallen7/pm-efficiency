from src import teams


def test_nicknames_and_cities():
    assert teams.normalize("NBA", "Knicks") == "NYK"
    assert teams.normalize("NBA", "Cavaliers") == "CLE"
    assert teams.normalize("NBA", "New York") == "NYK"  # unique in NBA
    assert teams.normalize("MLB", "Atlanta Braves") == "ATL"
    assert teams.normalize("NHL", "Canadiens") == "MTL"
    assert teams.normalize("NHL", "CAR Hurricanes") == "CAR"


def test_kalshi_codes_disambiguate():
    assert teams.normalize("MLB", "AZ") == "ARI"
    assert teams.normalize("MLB", "ATH") == "OAK"
    assert teams.normalize("MLB", "Athletics") == "OAK"
    assert teams.normalize("MLB", "LAA") == "LAA"
    assert teams.normalize("MLB", "Los Angeles A") == "LAA"
    assert teams.normalize("MLB", "CWS") == "CWS"


def test_ambiguous_bare_cities_are_dropped():
    # Two-team cities must NOT resolve from the bare city (precision).
    assert teams.normalize("MLB", "New York") is None
    assert teams.normalize("MLB", "Los Angeles") is None
    assert teams.normalize("MLB", "Chicago") is None
    assert teams.normalize("NHL", "New York") is None


def test_unknown_returns_none():
    assert teams.normalize("NBA", "Nonexistent") is None
    assert teams.normalize("XXX", "Knicks") is None
