"""SQLite storage layer.

Raw API objects land in `market.raw_json`; structured columns are promoted for
SQL joins/filters. Aggregation queries live as files in sql/ and are run from
the analysis modules, so the real SQL is visible in the repo (not hidden in
pandas). All upserts are idempotent so the pipeline is re-runnable.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import config

_SCHEMA = config.ROOT / "sql" / "schema.sql"


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA.read_text(encoding="utf-8"))
    return conn


def upsert_market(conn: sqlite3.Connection, *, platform: str, native_id: str,
                  raw: dict[str, Any], **cols: Any) -> None:
    """Insert/replace one market row. `cols` overrides the promoted columns."""
    row = {
        "platform": platform,
        "native_id": native_id,
        "event_id": cols.get("event_id"),
        "title": cols.get("title"),
        "slug": cols.get("slug"),
        "league": cols.get("league"),
        "home_team": cols.get("home_team"),
        "away_team": cols.get("away_team"),
        "outcome_team": cols.get("outcome_team"),
        "market_type": cols.get("market_type"),
        "game_time": cols.get("game_time"),
        "close_time": cols.get("close_time"),
        "status": cols.get("status"),
        "result": cols.get("result"),
        "price_ref": cols.get("price_ref"),
        "raw_json": json.dumps(raw, separators=(",", ":")),
        "fetched_at": int(time.time()),
    }
    cols_sql = ",".join(row)
    ph = ",".join("?" for _ in row)
    conn.execute(f"INSERT OR REPLACE INTO market ({cols_sql}) VALUES ({ph})",
                 tuple(row.values()))


def insert_price_points(conn: sqlite3.Connection, rows: Iterable[Sequence[Any]]) -> int:
    """rows: (platform, market_ref, ts, price, yes_bid, yes_ask, volume, oi, source)."""
    rows = list(rows)
    conn.executemany(
        "INSERT OR REPLACE INTO price_point "
        "(platform, market_ref, ts, price, yes_bid, yes_ask, volume, open_interest, source) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        rows,
    )
    return len(rows)


def insert_matched_pair(conn: sqlite3.Connection, p) -> None:
    """Persist one matcher.MatchedPair."""
    conn.execute(
        "INSERT OR REPLACE INTO matched_pair "
        "(league, game_date, market_type, line, side_label, kalshi_ticker, "
        " kalshi_outcome, kalshi_ref, poly_market_id, poly_slug, poly_outcome, "
        " poly_ref, confidence, reason, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (p.league, p.date, p.mtype, p.line, p.side_label, p.kalshi.native_id,
         p.kalshi.outcome_label, p.kalshi.price_ref, p.poly.native_id,
         p.poly.slug, p.poly.outcome_label, p.poly.price_ref, p.confidence,
         p.reason, int(time.time())),
    )


def run_sql_file(conn: sqlite3.Connection, name: str, params: dict[str, Any] | None = None):
    """Execute a named query from sql/ and return all rows."""
    sql = (config.ROOT / "sql" / name).read_text(encoding="utf-8")
    return conn.execute(sql, params or {}).fetchall()
