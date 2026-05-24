"""Phase 1 runner: build the SQL alignment table, then compute spread
distribution, convergence, and fee-aware tradeability; write artifacts + plots.

Usage: python scripts/analyze_phase1.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analysis, config, storage  # noqa: E402

ART = config.ARTIFACTS_DIR


def main() -> None:
    conn = storage.connect()
    # Build the aligned_bucket + pair_end tables in SQL.
    conn.executescript((config.ROOT / "sql" / "aligned.sql").read_text(encoding="utf-8"))
    conn.commit()

    raw = analysis.load(conn)
    df = analysis.quality_filter(raw)
    df = analysis.add_fee_columns(df)

    by_type = analysis.spread_stats(df, "market_type")
    by_league = analysis.spread_stats(df, "league")
    overall = analysis.spread_stats(df)
    conv = analysis.convergence(df)
    trade = analysis.tradeability(df)

    by_type.to_csv(ART / "spread_by_type.csv", index=False)
    by_league.to_csv(ART / "spread_by_league.csv", index=False)
    conv.to_csv(ART / "convergence.csv", index=False)
    trade.to_csv(ART / "tradeability_by_type.csv", index=False)

    analysis.plot_spread_distribution(df, ART / "spread_distribution.png")
    analysis.plot_convergence(df, ART / "convergence.png")
    meta = analysis.plot_example_path(conn, df, ART / "example_path.png")

    lines = []
    lines.append("PHASE 1 — cross-platform pricing efficiency (liquid matched pairs)")
    lines.append("=" * 78)
    lines.append(f"aligned buckets (raw): {len(raw)}   after quality filter "
                 f"(Kalshi quote width <= {analysis.MAX_QUOTE_WIDTH}): {len(df)}")
    lines.append(f"distinct pairs analyzed: {df['pair_id'].nunique()}")
    lines.append("")
    lines.append("SPREAD (|Kalshi - Polymarket|, probability units)")
    lines.append(overall.to_string(index=False))
    lines.append("\nby market type:")
    lines.append(by_type.to_string(index=False))
    lines.append("\nby league:")
    lines.append(by_league.to_string(index=False))
    lines.append("\nCONVERGENCE — spread vs hours to resolution:")
    lines.append(conv.to_string(index=False))
    lines.append("\nFEE-AWARE TRADEABILITY (round-trip fees both sides; UPPER BOUND"
                 " — excludes Polymarket book/execution cost):")
    lines.append(trade.to_string(index=False))
    report = "\n".join(lines)
    (ART / "phase1_summary.txt").write_text(report, encoding="utf-8")
    print(report)
    print(f"\nplots + csv -> {ART}")
    if meta:
        print(f"example path: {meta[0]} {meta[1]} {meta[2]}  ({meta[3]} <-> {meta[4]})")


if __name__ == "__main__":
    main()
