"""Cross-platform market matcher.

Turns raw market objects from each platform into canonical *binary outcomes*
(one YES condition each), then matches Kalshi<->Polymarket on an exact key:

  moneyline : (league, date, {teams}, 'ML', winner_team)
  spread    : (league, date, {teams}, 'SP', favored_team, abs_line)
  total     : (league, date, {teams}, 'TO', total_line)

Precision over recall throughout:
  * only whitelisted full-game markets survive parsing (see parsing.py);
  * a team that doesn't normalize (unknown/ambiguous) kills the outcome;
  * a key with multiple candidates on either side (doubleheaders, dupes) is
    dropped unless time-of-day disambiguates it cleanly.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from . import parsing, teams
from .clients.polymarket import PolymarketClient
from .util import to_unix


@dataclass(frozen=True)
class Outcome:
    platform: str
    league: str
    date: str
    mtype: str                 # moneyline | spread | total
    key: tuple
    side_label: str
    native_id: str             # kalshi ticker | poly market id
    price_ref: str             # kalshi ticker | poly token id
    outcome_label: str         # raw outcome text shown to a human
    slug: str | None
    teams: frozenset
    line: float | None = None
    time_hint: int | None = None


@dataclass
class MatchedPair:
    league: str
    date: str
    mtype: str
    line: float | None
    side_label: str
    kalshi: Outcome
    poly: Outcome
    confidence: float
    reason: str
    extras: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Kalshi extraction
# --------------------------------------------------------------------------- #
def kalshi_outcomes_from_markets(raw_markets: list[dict]) -> list[Outcome]:
    # Group by event so we can resolve the game's two teams.
    by_event: dict[str, list[dict]] = defaultdict(list)
    for m in raw_markets:
        ev = m.get("event_ticker") or (m.get("ticker", "").rsplit("-", 1)[0])
        by_event[ev].append(m)

    out: list[Outcome] = []
    for ev, mkts in by_event.items():
        series = (mkts[0].get("ticker") or "").split("-")[0]
        info = parsing.kalshi_series_info(series)
        if not info:
            continue
        league, mtype = info
        team_set = _kalshi_event_teams(league, mtype, mkts)
        if team_set is None:
            continue
        for m in mkts:
            o = _kalshi_one(league, mtype, team_set, m)
            if o:
                out.append(o)
    return out


def _kalshi_event_teams(league: str, mtype: str, mkts: list[dict]) -> frozenset | None:
    """The two canonical teams in a Kalshi event.

    Tries, in order: per-market tail codes; partition of the event-ticker
    team-blob into two valid codes; the title "A vs/at B".
    """
    # 1) tail codes across the event's markets (spread/moneyline)
    codes: set[str] = set()
    for m in mkts:
        tail = (m.get("ticker") or "").rsplit("-", 1)[-1]
        code, _ = parsing.split_team_line(tail)
        c = teams.normalize(league, code) if code else None
        if c:
            codes.add(c)
    if len(codes) == 2:
        return frozenset(codes)

    # 2) partition the team-blob from the event ticker (works for totals too)
    for m in mkts:
        pt = parsing.parse_kalshi_ticker(m.get("ticker") or "", league)
        if pt:
            ts = _partition_blob(league, pt["team_blob"])
            if ts:
                return ts

    # 3) title fallback
    for m in mkts:
        ts = [teams.normalize(league, t) for t in parsing.teams_from_vs(m.get("title"))]
        ts = [t for t in ts if t]
        if len(set(ts)) == 2:
            return frozenset(ts)
    return None


def _partition_blob(league: str, blob: str) -> frozenset | None:
    """Split a concatenated team-code blob ('NYKCLE','COLAZ') into two valid,
    distinct canonical teams. Ambiguous (multiple valid splits) -> None."""
    blob = "".join(ch for ch in (blob or "") if ch.isalpha())
    found = set()
    for i in range(2, len(blob) - 1):
        a, b = teams.normalize(league, blob[:i]), teams.normalize(league, blob[i:])
        if a and b and a != b:
            found.add(frozenset((a, b)))
    return next(iter(found)) if len(found) == 1 else None


def _kalshi_one(league: str, mtype: str, team_set: frozenset, m: dict) -> Outcome | None:
    ticker = m.get("ticker") or ""
    pt = parsing.parse_kalshi_ticker(ticker, league)
    if not pt:
        return None
    date = pt["date"]
    time_hint = to_unix(m.get("close_time"))
    tail = ticker.rsplit("-", 1)[-1]
    code, _ = parsing.split_team_line(tail)
    yes_sub = m.get("yes_sub_title")

    if mtype == "moneyline":
        winner = teams.normalize(league, code)
        if not winner or winner not in team_set:
            return None
        key = (league, date, team_set, "ML", winner)
        return Outcome("kalshi", league, date, "moneyline", key,
                       f"{winner} win", ticker, ticker, yes_sub or winner,
                       None, team_set, None, time_hint)

    if mtype == "spread":
        line_team = teams.normalize(league, code)
        line = parsing.parse_line_from_text(yes_sub)
        if not line_team or line is None or line_team not in team_set:
            return None
        key = (league, date, team_set, "SP", line_team, line)
        return Outcome("kalshi", league, date, "spread", key,
                       f"{line_team} -{line}", ticker, ticker, yes_sub or "",
                       None, team_set, line, time_hint)

    if mtype == "total":
        line = parsing.parse_line_from_text(yes_sub)
        if line is None:
            return None
        key = (league, date, team_set, "TO", line)
        return Outcome("kalshi", league, date, "total", key,
                       f"Over {line}", ticker, ticker, yes_sub or "",
                       None, team_set, line, time_hint)
    return None


# --------------------------------------------------------------------------- #
# Polymarket extraction
# --------------------------------------------------------------------------- #
def poly_outcomes_from_market(m: dict) -> list[Outcome]:
    mtype = parsing.poly_market_type(m.get("sportsMarketType"))
    if not mtype:
        return []
    sl = parsing.parse_poly_slug(m.get("slug"))
    if not sl:
        return []
    league, date = sl["league"], sl["date"]
    tokens = PolymarketClient.parse_token_ids(m)
    outcomes = PolymarketClient.parse_outcomes(m)
    if len(tokens) != 2 or len(outcomes) != 2:
        return []
    mid = str(m.get("id"))
    slug = m.get("slug")
    time_hint = to_unix(m.get("gameStartTime"))

    if mtype == "moneyline":
        t0, t1 = teams.normalize(league, outcomes[0]), teams.normalize(league, outcomes[1])
        if not t0 or not t1 or t0 == t1:
            return []
        team_set = frozenset((t0, t1))
        res = []
        for tok, lbl, canon in ((tokens[0], outcomes[0], t0), (tokens[1], outcomes[1], t1)):
            key = (league, date, team_set, "ML", canon)
            res.append(Outcome("polymarket", league, date, "moneyline", key,
                               f"{canon} win", mid, tok, lbl, slug, team_set,
                               None, time_hint))
        return res

    if mtype == "spread":
        t0, t1 = teams.normalize(league, outcomes[0]), teams.normalize(league, outcomes[1])
        if not t0 or not t1 or t0 == t1:
            return []
        team_set = frozenset((t0, t1))
        signed = _poly_signed_line(m, outcomes[0])
        if signed is None:
            return []
        # The favored (negative-line) side's YES == "team wins by over |line|".
        if signed < 0:
            fav_tok, fav_lbl, fav = tokens[0], outcomes[0], t0
        elif signed > 0:
            fav_tok, fav_lbl, fav = tokens[1], outcomes[1], t1
        else:
            return []  # pick'em (0) has no "wins by over" equivalent
        line = abs(signed)
        key = (league, date, team_set, "SP", fav, line)
        return [Outcome("polymarket", league, date, "spread", key,
                        f"{fav} -{line}", mid, fav_tok, fav_lbl, slug, team_set,
                        line, time_hint)]

    if mtype == "total":
        line = _poly_total_line(m)
        if line is None:
            return []
        tset = [teams.normalize(league, t) for t in parsing.teams_from_vs(m.get("question"))]
        tset = [t for t in tset if t]
        if len(set(tset)) != 2:
            # fall back to slug abbreviations
            tset = [teams.normalize(league, sl["away"]), teams.normalize(league, sl["home"])]
            tset = [t for t in tset if t]
            if len(set(tset)) != 2:
                return []
        team_set = frozenset(tset)
        # outcomes are [Over, Under]; token[0] == Over.
        over_idx = 0 if outcomes[0].strip().lower() == "over" else 1
        key = (league, date, team_set, "TO", line)
        return [Outcome("polymarket", league, date, "total", key,
                        f"Over {line}", mid, tokens[over_idx], outcomes[over_idx],
                        slug, team_set, line, time_hint)]
    return []


def _poly_signed_line(m: dict, first_outcome: str) -> float | None:
    """Signed line for outcomes[0]. Prefer the question parenthetical
    ('Spread: Knicks (-14.5)'); fall back to the `line` field."""
    q = str(m.get("question", ""))
    import re
    mt = re.search(r"\(([+-]?\d+(?:\.\d+)?)\)", q)
    if mt:
        return float(mt.group(1))
    ln = m.get("line")
    try:
        return float(ln)
    except (TypeError, ValueError):
        return None


def _poly_total_line(m: dict) -> float | None:
    ln = m.get("line")
    try:
        if ln is not None:
            return float(ln)
    except (TypeError, ValueError):
        pass
    return parsing.parse_line_from_text(str(m.get("question", "")))


# --------------------------------------------------------------------------- #
# Matching
# --------------------------------------------------------------------------- #
def match(kalshi: list[Outcome], poly: list[Outcome]) -> list[MatchedPair]:
    k_by_key: dict[tuple, list[Outcome]] = defaultdict(list)
    p_by_key: dict[tuple, list[Outcome]] = defaultdict(list)
    for o in kalshi:
        k_by_key[o.key].append(o)
    for o in poly:
        p_by_key[o.key].append(o)

    pairs: list[MatchedPair] = []
    for key in set(k_by_key) & set(p_by_key):
        ks, ps = k_by_key[key], p_by_key[key]
        chosen = _resolve(ks, ps)
        if not chosen:
            continue
        ko, po, conf, reason = chosen
        pairs.append(MatchedPair(
            league=ko.league, date=ko.date, mtype=ko.mtype, line=ko.line,
            side_label=ko.side_label, kalshi=ko, poly=po,
            confidence=conf, reason=reason))

    return _dedupe_moneyline(pairs)


def _resolve(ks: list[Outcome], ps: list[Outcome]):
    """Pick one (kalshi, poly) for a key, or None if ambiguous."""
    if len(ks) == 1 and len(ps) == 1:
        return ks[0], ps[0], 0.99, "exact key (league+date+teams+type+line)"
    # Ambiguous (doubleheader / duplicate). Try to disambiguate by game time.
    if all(o.time_hint for o in ks) and all(o.time_hint for o in ps):
        used = set()
        best = None
        for ko in ks:
            cand = min((p for p in ps if id(p) not in used),
                       key=lambda p: abs(p.time_hint - ko.time_hint), default=None)
            if cand and abs(cand.time_hint - ko.time_hint) <= 6 * 3600:
                best = (ko, cand, 0.85, "key + game-time disambiguation")
                used.add(id(cand))
        if best:
            return best
    return None  # drop to preserve precision


def _dedupe_moneyline(pairs: list[MatchedPair]) -> list[MatchedPair]:
    """Moneyline yields both complementary sides; keep one per game."""
    seen: dict[tuple, MatchedPair] = {}
    others: list[MatchedPair] = []
    for p in pairs:
        if p.mtype != "moneyline":
            others.append(p)
            continue
        gid = (p.league, p.date, p.kalshi.teams)
        # deterministic: keep the alphabetically-first winning team's side
        if gid not in seen or p.side_label < seen[gid].side_label:
            seen[gid] = p
    return others + list(seen.values())
