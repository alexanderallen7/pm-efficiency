"""Small shared helpers (timestamp parsing, etc.)."""
from __future__ import annotations

import datetime as _dt


def to_unix(value) -> int | None:
    """Coerce a Kalshi/Polymarket timestamp to unix seconds.

    Accepts unix int/float, numeric strings, or RFC3339/ISO8601 strings like
    '2026-05-22T01:21:04Z'. Returns None if it can't be parsed.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    try:
        dt = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_dt.timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return None


def to_iso_date(value) -> str | None:
    """Unix or ISO timestamp -> 'YYYY-MM-DD' (UTC)."""
    u = to_unix(value)
    if u is None:
        return None
    return _dt.datetime.fromtimestamp(u, _dt.timezone.utc).date().isoformat()
