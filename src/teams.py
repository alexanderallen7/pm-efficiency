"""Per-league team normalization.

Both platforms name teams differently:
  - Polymarket outcomes use nicknames / "City Nickname" ("Knicks", "New York Mets").
  - Kalshi exposes the team CODE in the market ticker ("...-NYK", "...-AZ", "...-LAA")
    and a city/abbr in yes_sub ("New York", "Los Angeles A").

We map every known alias to a canonical team code per league. Precision over
recall: ambiguous bare-city names in two-team cities (MLB/NFL New York & Los
Angeles & Chicago, NHL/NFL New York) are intentionally NOT aliases, so they
resolve to None and the pair is dropped rather than mismatched.
"""
from __future__ import annotations

import re

# canonical_code -> list of aliases (free-form; normalized at load time)
_RAW: dict[str, dict[str, list[str]]] = {
    "NBA": {
        "ATL": ["hawks", "atlanta hawks", "atlanta", "atl"],
        "BOS": ["celtics", "boston celtics", "boston", "bos"],
        "BKN": ["nets", "brooklyn nets", "brooklyn", "bkn", "bn"],
        "CHA": ["hornets", "charlotte hornets", "charlotte", "cha", "cho"],
        "CHI": ["bulls", "chicago bulls", "chicago", "chi"],
        "CLE": ["cavaliers", "cavs", "cleveland cavaliers", "cleveland", "cle"],
        "DAL": ["mavericks", "mavs", "dallas mavericks", "dallas", "dal"],
        "DEN": ["nuggets", "denver nuggets", "denver", "den"],
        "DET": ["pistons", "detroit pistons", "detroit", "det"],
        "GSW": ["warriors", "golden state warriors", "golden state", "gsw", "gs"],
        "HOU": ["rockets", "houston rockets", "houston", "hou"],
        "IND": ["pacers", "indiana pacers", "indiana", "ind"],
        "LAC": ["clippers", "la clippers", "los angeles clippers", "lac"],
        "LAL": ["lakers", "la lakers", "los angeles lakers", "lal"],
        "MEM": ["grizzlies", "memphis grizzlies", "memphis", "mem"],
        "MIA": ["heat", "miami heat", "miami", "mia"],
        "MIL": ["bucks", "milwaukee bucks", "milwaukee", "mil"],
        "MIN": ["timberwolves", "wolves", "minnesota timberwolves", "minnesota", "min"],
        "NOP": ["pelicans", "new orleans pelicans", "new orleans", "nop", "no"],
        "NYK": ["knicks", "new york knicks", "new york", "nyk", "ny"],
        "OKC": ["thunder", "oklahoma city thunder", "oklahoma city", "okc"],
        "ORL": ["magic", "orlando magic", "orlando", "orl"],
        "PHI": ["76ers", "sixers", "philadelphia 76ers", "philadelphia", "phi"],
        "PHX": ["suns", "phoenix suns", "phoenix", "phx", "pho"],
        "POR": ["trail blazers", "blazers", "portland trail blazers", "portland", "por"],
        "SAC": ["kings", "sacramento kings", "sacramento", "sac"],
        "SAS": ["spurs", "san antonio spurs", "san antonio", "sas", "sa"],
        "TOR": ["raptors", "toronto raptors", "toronto", "tor"],
        "UTA": ["jazz", "utah jazz", "utah", "uta"],
        "WAS": ["wizards", "washington wizards", "washington", "was", "wsh"],
    },
    "MLB": {
        "ARI": ["diamondbacks", "dbacks", "d-backs", "arizona diamondbacks", "arizona", "ari", "az"],
        "ATL": ["braves", "atlanta braves", "atlanta", "atl"],
        "BAL": ["orioles", "baltimore orioles", "baltimore", "bal"],
        "BOS": ["red sox", "boston red sox", "boston", "bos"],
        "CHC": ["cubs", "chicago cubs", "chc", "chn"],
        "CWS": ["white sox", "chicago white sox", "cws", "chw"],
        "CIN": ["reds", "cincinnati reds", "cincinnati", "cin"],
        "CLE": ["guardians", "cleveland guardians", "cleveland", "cle"],
        "COL": ["rockies", "colorado rockies", "colorado", "col"],
        "DET": ["tigers", "detroit tigers", "detroit", "det"],
        "HOU": ["astros", "houston astros", "houston", "hou"],
        "KC": ["royals", "kansas city royals", "kansas city", "kc", "kcr"],
        "LAA": ["angels", "los angeles angels", "anaheim angels", "los angeles a", "la angels", "laa", "ana"],
        "LAD": ["dodgers", "los angeles dodgers", "la dodgers", "lad"],
        "MIA": ["marlins", "miami marlins", "miami", "mia"],
        "MIL": ["brewers", "milwaukee brewers", "milwaukee", "mil"],
        "MIN": ["twins", "minnesota twins", "minnesota", "min"],
        "NYM": ["mets", "new york mets", "nym", "nyn"],
        "NYY": ["yankees", "new york yankees", "nyy", "nya"],
        "OAK": ["athletics", "oakland athletics", "oakland", "oak", "ath", "as"],
        "PHI": ["phillies", "philadelphia phillies", "philadelphia", "phi"],
        "PIT": ["pirates", "pittsburgh pirates", "pittsburgh", "pit"],
        "SD": ["padres", "san diego padres", "san diego", "sd", "sdp"],
        "SF": ["giants", "san francisco giants", "san francisco", "sf", "sfg"],
        "SEA": ["mariners", "seattle mariners", "seattle", "sea"],
        "STL": ["cardinals", "st louis cardinals", "st louis", "stl"],
        "TB": ["rays", "tampa bay rays", "tampa bay", "tb", "tbr"],
        "TEX": ["rangers", "texas rangers", "texas", "tex"],
        "TOR": ["blue jays", "toronto blue jays", "toronto", "tor"],
        "WSH": ["nationals", "washington nationals", "washington", "wsh", "was", "wsn"],
    },
    "NHL": {
        "ANA": ["ducks", "anaheim ducks", "anaheim", "ana"],
        "BOS": ["bruins", "boston bruins", "boston", "bos"],
        "BUF": ["sabres", "buffalo sabres", "buffalo", "buf"],
        "CGY": ["flames", "calgary flames", "calgary", "cgy", "cal"],
        "CAR": ["hurricanes", "carolina hurricanes", "carolina", "car"],
        "CHI": ["blackhawks", "chicago blackhawks", "chicago", "chi"],
        "COL": ["avalanche", "colorado avalanche", "colorado", "col"],
        "CBJ": ["blue jackets", "columbus blue jackets", "columbus", "cbj"],
        "DAL": ["stars", "dallas stars", "dallas", "dal"],
        "DET": ["red wings", "detroit red wings", "detroit", "det"],
        "EDM": ["oilers", "edmonton oilers", "edmonton", "edm"],
        "FLA": ["panthers", "florida panthers", "florida", "fla"],
        "LAK": ["kings", "los angeles kings", "la kings", "los angeles", "lak"],
        "MIN": ["wild", "minnesota wild", "minnesota", "min"],
        "MTL": ["canadiens", "montreal canadiens", "montreal", "mtl", "mon"],
        "NSH": ["predators", "nashville predators", "nashville", "nsh"],
        "NJD": ["devils", "new jersey devils", "new jersey", "njd", "nj"],
        "NYI": ["islanders", "new york islanders", "nyi"],
        "NYR": ["rangers", "new york rangers", "nyr"],
        "OTT": ["senators", "ottawa senators", "ottawa", "ott"],
        "PHI": ["flyers", "philadelphia flyers", "philadelphia", "phi"],
        "PIT": ["penguins", "pittsburgh penguins", "pittsburgh", "pit"],
        "SJS": ["sharks", "san jose sharks", "san jose", "sjs", "sj"],
        "SEA": ["kraken", "seattle kraken", "seattle", "sea"],
        "STL": ["blues", "st louis blues", "st louis", "stl"],
        "TBL": ["lightning", "tampa bay lightning", "tampa bay", "tbl", "tb", "tampa"],
        "TOR": ["maple leafs", "leafs", "toronto maple leafs", "toronto", "tor"],
        "VAN": ["canucks", "vancouver canucks", "vancouver", "van"],
        "VGK": ["golden knights", "vegas golden knights", "vegas", "vgk", "las"],
        "WSH": ["capitals", "washington capitals", "washington", "wsh", "was"],
        "WPG": ["jets", "winnipeg jets", "winnipeg", "wpg"],
        "UTA": ["mammoth", "utah mammoth", "utah hockey club", "utah", "uta"],
    },
    "NFL": {
        "ARI": ["cardinals", "arizona cardinals", "arizona", "ari"],
        "ATL": ["falcons", "atlanta falcons", "atlanta", "atl"],
        "BAL": ["ravens", "baltimore ravens", "baltimore", "bal"],
        "BUF": ["bills", "buffalo bills", "buffalo", "buf"],
        "CAR": ["panthers", "carolina panthers", "carolina", "car"],
        "CHI": ["bears", "chicago bears", "chicago", "chi"],
        "CIN": ["bengals", "cincinnati bengals", "cincinnati", "cin"],
        "CLE": ["browns", "cleveland browns", "cleveland", "cle"],
        "DAL": ["cowboys", "dallas cowboys", "dallas", "dal"],
        "DEN": ["broncos", "denver broncos", "denver", "den"],
        "DET": ["lions", "detroit lions", "detroit", "det"],
        "GB": ["packers", "green bay packers", "green bay", "gb", "gnb"],
        "HOU": ["texans", "houston texans", "houston", "hou"],
        "IND": ["colts", "indianapolis colts", "indianapolis", "ind"],
        "JAX": ["jaguars", "jacksonville jaguars", "jacksonville", "jax", "jac"],
        "KC": ["chiefs", "kansas city chiefs", "kansas city", "kc", "kan"],
        "LV": ["raiders", "las vegas raiders", "las vegas", "lv", "lvr"],
        "LAC": ["chargers", "los angeles chargers", "la chargers", "lac"],
        "LAR": ["rams", "los angeles rams", "la rams", "lar"],
        "MIA": ["dolphins", "miami dolphins", "miami", "mia"],
        "MIN": ["vikings", "minnesota vikings", "minnesota", "min"],
        "NE": ["patriots", "new england patriots", "new england", "ne", "nwe"],
        "NO": ["saints", "new orleans saints", "new orleans", "no", "nor"],
        "NYG": ["giants", "new york giants", "nyg"],
        "NYJ": ["jets", "new york jets", "nyj"],
        "PHI": ["eagles", "philadelphia eagles", "philadelphia", "phi"],
        "PIT": ["steelers", "pittsburgh steelers", "pittsburgh", "pit"],
        "SF": ["49ers", "niners", "san francisco 49ers", "san francisco", "sf", "sfo"],
        "SEA": ["seahawks", "seattle seahawks", "seattle", "sea"],
        "TB": ["buccaneers", "bucs", "tampa bay buccaneers", "tampa bay", "tb", "tampa"],
        "TEN": ["titans", "tennessee titans", "tennessee", "ten"],
        "WAS": ["commanders", "washington commanders", "washington", "was", "wsh"],
    },
}


def _norm(s: str) -> str:
    s = s.lower().replace(".", " ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# Build alias -> canonical, flagging collisions (an alias mapping to >1 team is
# dropped to preserve precision).
_INDEX: dict[str, dict[str, str | None]] = {}
for _lg, _teams in _RAW.items():
    idx: dict[str, str | None] = {}
    for canon, aliases in _teams.items():
        for a in [canon] + aliases:
            na = _norm(a)
            if na in idx and idx[na] != canon:
                idx[na] = None  # ambiguous -> unusable
            else:
                idx.setdefault(na, canon)
    _INDEX[_lg] = idx


def normalize(league: str, raw: str | None) -> str | None:
    """Return canonical team code, or None if unknown/ambiguous."""
    if not raw:
        return None
    lg = league.upper()
    if lg not in _INDEX:
        return None
    idx = _INDEX[lg]
    s = _norm(raw)
    if s in idx:
        return idx[s]
    # Fallback for Kalshi's "ABBR Nickname" yes_sub form ("CAR Hurricanes",
    # "MTL Canadiens"): if first token and the remainder agree on one team, use it.
    parts = s.split()
    if len(parts) >= 2:
        first = idx.get(parts[0])
        rest = idx.get(" ".join(parts[1:]))
        if first and (rest is None or rest == first):
            return first
        if rest and (first is None or first == rest):
            return rest
    return None


def teams(league: str) -> list[str]:
    return sorted(_RAW.get(league.upper(), {}))
