"""Pipeline: ingest market metadata -> match -> write matched_pairs + validation.

Usage:
    python scripts/build_matches.py [--window DAYS] [--offline] [--no-ingest]

Outputs:
    data/pm.db           matched_pair table
    artifacts/matched_pairs.csv
    artifacts/matched_pairs_validation.txt   (human eyeball table)
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config, ingest, matcher, storage  # noqa: E402


def load_raw(conn, platform: str) -> list[dict]:
    rows = conn.execute("SELECT raw_json FROM market WHERE platform=?", (platform,)).fetchall()
    return [json.loads(r["raw_json"]) for r in rows]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", type=int, default=30, help="lookback days")
    ap.add_argument("--offline", action="store_true", help="cache-only, no network")
    ap.add_argument("--no-ingest", action="store_true", help="skip ingest, reuse DB")
    args = ap.parse_args()

    conn = storage.connect()

    if not args.no_ingest:
        nk = ingest.ingest_kalshi(conn, args.window, offline=args.offline)
        npy = ingest.ingest_polymarket(conn, args.window, offline=args.offline)
        print(f"ingested  kalshi={nk}  polymarket={npy} markets")

    k_raw = load_raw(conn, "kalshi")
    p_raw = load_raw(conn, "polymarket")
    print(f"loaded    kalshi={len(k_raw)}  polymarket={len(p_raw)} raw markets")

    k_out = matcher.kalshi_outcomes_from_markets(k_raw)
    p_out = [o for m in p_raw for o in matcher.poly_outcomes_from_market(m)]
    print(f"outcomes  kalshi={len(k_out)}  polymarket={len(p_out)}")

    pairs = matcher.match(k_out, p_out)
    print(f"matched   {len(pairs)} pairs")

    # Persist
    conn.execute("DELETE FROM matched_pair")
    for p in pairs:
        storage.insert_matched_pair(conn, p)
    conn.commit()

    _write_csv(pairs)
    _write_validation(pairs, k_out, p_out)


def _safe_path(path: Path) -> Path:
    """Return `path`, or a fallback if it's locked (e.g. open in Excel)."""
    try:
        with path.open("a", encoding="utf-8"):
            pass
        return path
    except PermissionError:
        alt = path.with_name(f"{path.stem}.new{path.suffix}")
        print(f"  ! {path.name} is locked (open elsewhere?) — writing {alt.name} instead")
        return alt


def _write_csv(pairs) -> None:
    path = _safe_path(config.ARTIFACTS_DIR / "matched_pairs.csv")
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["league", "date", "type", "line", "side", "kalshi_ticker",
                    "kalshi_outcome", "poly_slug", "poly_outcome", "confidence", "reason"])
        for p in sorted(pairs, key=lambda x: (x.league, x.date, x.mtype, str(x.line))):
            w.writerow([p.league, p.date, p.mtype, p.line, p.side_label,
                        p.kalshi.native_id, p.kalshi.outcome_label, p.poly.slug,
                        p.poly.outcome_label, p.confidence, p.reason])
    print(f"wrote {path}")


def _write_validation(pairs, k_out, p_out) -> None:
    path = _safe_path(config.ARTIFACTS_DIR / "matched_pairs_validation.txt")
    by_type = Counter(p.mtype for p in pairs)
    by_league = Counter(p.league for p in pairs)
    lines = []
    lines.append("MATCHED PAIRS — eyeball validation")
    lines.append("=" * 100)
    lines.append(f"total pairs: {len(pairs)}   by type: {dict(by_type)}   "
                 f"by league: {dict(by_league)}")
    lines.append(f"kalshi outcomes: {len(k_out)}   poly outcomes: {len(p_out)}")
    lines.append("")
    hdr = f"{'LG':<4}{'DATE':<12}{'TYPE':<10}{'SIDE':<18}{'KALSHI':<34}{'POLYMARKET':<40}"
    for mt in ("moneyline", "spread", "total"):
        sub = [p for p in pairs if p.mtype == mt]
        lines.append(f"\n----- {mt.upper()} ({len(sub)}) " + "-" * 60)
        lines.append(hdr)
        for p in sorted(sub, key=lambda x: (x.league, x.date, x.side_label))[:80]:
            k = f"{p.kalshi.outcome_label[:20]} [{p.kalshi.native_id[-16:]}]"
            po = f"{p.poly.outcome_label[:14]} [{(p.poly.slug or '')[:32]}]"
            lines.append(f"{p.league:<4}{p.date:<12}{p.mtype:<10}"
                         f"{p.side_label[:17]:<18}{k:<34}{po:<40}")
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
