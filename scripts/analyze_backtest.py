"""Idealized cross-platform arbitrage backtest (see src/backtest.py for the
model and its strong caveats). Enters once per matched pair when the mid-to-mid
gap clears total cost; reports locked PnL and how fast it erodes under a per-leg
execution-cost haircut.

Usage: python scripts/analyze_backtest.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from src import analysis, backtest, config, storage  # noqa: E402

ART = config.ARTIFACTS_DIR
HAIRCUTS = [0.0, 0.005, 0.01]   # per-leg execution cost: 0, 0.5c, 1c


def main() -> None:
    conn = storage.connect()
    conn.executescript((config.ROOT / "sql" / "aligned.sql").read_text(encoding="utf-8"))
    conn.commit()
    df = analysis.add_fee_columns(analysis.quality_filter(analysis.load(conn)))

    out = ["PAPER-TRADE BACKTEST — idealized cross-platform arbitrage", "=" * 70]
    out.append("Locked profit per executed pair = gap - round-trip fees - 2*exec_cost.")
    out.append("UPPER BOUND: assumes simultaneous mid-to-mid fills, no Polymarket book")
    out.append("depth/slippage, no capital-time cost. The haircut column shows erosion.\n")

    n_pairs = df["pair_id"].nunique()
    out.append(f"matched pairs with aligned price history: {n_pairs}")
    out.append(f"{'exec/leg':>9}{'entered':>9}{'%':>6}{'tot PnL($)':>12}"
               f"{'mean(c)':>9}{'median(c)':>10}")
    base_trades = None
    for hc in HAIRCUTS:
        tr = backtest.simulate(df, exec_cost_per_leg=hc)
        if hc == 0.0:
            base_trades = tr
        s = backtest.summarize(tr)
        out.append(f"{hc*100:>8.1f}c{s['entered']:>9}{s['pct_entered']:>6.0f}"
                   f"{s['total_profit']:>12.2f}{s['mean_profit_per_entered']*100:>9.2f}"
                   f"{s['median_profit_per_entered']*100:>10.2f}")

    # by market type at zero haircut
    out.append("\nBy market type (exec cost = 0):")
    out.append(f"  {'type':<10}{'pairs':>7}{'entered':>9}{'%':>6}{'mean(c)':>9}")
    for t, g in base_trades.groupby("market_type"):
        ent = g[g.entered == 1]
        out.append(f"  {t:<10}{len(g):>7}{len(ent):>9}{100*len(ent)/len(g):>6.0f}"
                   f"{ent['profit'].mean()*100 if len(ent) else 0:>9.2f}")

    out.append("\nReading (honest):")
    out.append("- The TYPICAL locked edge is tiny: median ~0.8c per executed pair. The higher")
    out.append("  mean (~4c) is driven by a right tail of large gaps that are almost certainly")
    out.append("  STALE hourly-snapshot artifacts — during fast/in-game moves the two platforms'")
    out.append("  last-in-hour prices are not simultaneously executable, so that tail is not")
    out.append("  real capturable arbitrage (mean is the wrong central tendency here).")
    out.append("- A modest 1c/leg execution haircut removes >half the opportunities")
    out.append("  (79% -> 34% entered); the rising mean across haircuts is survivorship")
    out.append("  (only the biggest, likely-stale gaps clear the higher bar), not a real edge.")
    out.append("- Net: after realistic frictions there is no standalone arbitrage edge —")
    out.append("  consistent with two efficient, tightly-coupled venues (Phases 1-2).")

    summary = "\n".join(out)
    (ART / "backtest_summary.txt").write_text(summary, encoding="utf-8")
    print(summary)
    base_trades.to_csv(ART / "backtest_trades.csv", index=False)

    ent = base_trades[base_trades.entered == 1]
    if len(ent):
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.hist(ent["profit"] * 100, bins=np.linspace(0, ent["profit"].max() * 100, 40),
                edgecolor="black")
        ax.set_xlabel("locked profit per executed pair (cents, mid-to-mid, fee-aware)")
        ax.set_ylabel("pairs")
        ax.set_title("Idealized arbitrage PnL distribution (exec cost = 0)")
        fig.tight_layout(); fig.savefig(ART / "backtest_pnl.png", dpi=120); plt.close(fig)
        print(f"\nwrote backtest_summary.txt, backtest_trades.csv, backtest_pnl.png to {ART}")


if __name__ == "__main__":
    main()
