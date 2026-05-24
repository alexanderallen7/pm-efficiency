"""Phase 2: lead-lag between Kalshi and Polymarket on liquid moneyline games.

Cross-correlation of 1-min returns (which platform's moves precede the other's)
plus bidirectional Granger causality. Writes per-pair results, a summary, and
two plots. See src/leadlag.py for the sign convention and honest caveats.

Usage: python scripts/analyze_phase2.py [--max-lag 10] [--granger-lag 5]
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from src import config, leadlag, storage  # noqa: E402

KSRC, PSRC = "kalshi_candlestick_1m", "poly_prices_history_1m"
MIN_DENSITY = 0.02   # >=2% of minutes show a price change on each side
MIN_STEPS = 60       # >=60 min of aligned returns


def series(conn, ref: str, source: str):
    return [(r["ts"], r["price"]) for r in conn.execute(
        "SELECT ts, price FROM price_point WHERE market_ref=? AND source=? ORDER BY ts",
        (ref, source))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-lag", type=int, default=10)
    ap.add_argument("--granger-lag", type=int, default=5)
    args = ap.parse_args()

    conn = storage.connect()
    pairs = conn.execute("SELECT * FROM matched_pair WHERE market_type='moneyline'").fetchall()

    results = []
    corr_stack = []
    lags_ref = list(range(-args.max_lag, args.max_lag + 1))
    skipped = Counter()

    for r in pairs:
        ks = series(conn, r["kalshi_ref"], KSRC)
        ps = series(conn, r["poly_ref"], PSRC)
        a = leadlag.align_returns(ks, ps)
        if not a:
            skipped["no_overlap"] += 1
            continue
        if a["n"] < MIN_STEPS or a["k_density"] < MIN_DENSITY or a["p_density"] < MIN_DENSITY:
            skipped["too_inactive"] += 1
            continue

        lags, corrs, best_lag, best_corr = leadlag.cross_correlation(a["kr"], a["pr"], args.max_lag)
        if best_lag is None:
            skipped["degenerate"] += 1
            continue
        corr_stack.append(corrs)

        p_poly, p_kalshi = leadlag.granger_pvalues(a["kr"], a["pr"], args.granger_lag)
        cls = leadlag.classify(p_poly, p_kalshi)

        results.append({
            "league": r["league"], "date": r["game_date"], "side": r["side_label"],
            "n": a["n"], "k_density": round(a["k_density"], 3), "p_density": round(a["p_density"], 3),
            "best_lag_min": best_lag, "best_corr": round(best_corr, 3),
            "p_poly_leads": p_poly, "p_kalshi_leads": p_kalshi, "granger_class": cls,
            "kalshi_ticker": r["kalshi_ticker"], "poly_slug": r["poly_slug"],
        })

    _report(results, corr_stack, lags_ref, skipped, args)


def _report(results, corr_stack, lags, skipped, args) -> None:
    n = len(results)
    out = []
    out.append("PHASE 2 — lead-lag (liquid moneyline, 1-min returns)")
    out.append("=" * 78)
    out.append(f"pairs analyzed: {n}   skipped: {dict(skipped)}")
    if not n:
        Path(config.ARTIFACTS_DIR / "phase2_summary.txt").write_text("\n".join(out), encoding="utf-8")
        print("\n".join(out)); return

    best_lags = np.array([r["best_lag_min"] for r in results], float)
    kdens = np.median([r["k_density"] for r in results])
    pdens = np.median([r["p_density"] for r in results])
    out.append(f"median update density per minute  kalshi={kdens:.2f}  polymarket={pdens:.2f}")
    out.append("(if one is much lower, forward-fill biases it toward 'lagging' — read with care)")
    out.append("")

    # Cross-correlation summary
    lead_k = int(np.sum(best_lags > 0)); lead_p = int(np.sum(best_lags < 0)); sync = int(np.sum(best_lags == 0))
    out.append("CROSS-CORRELATION (peak lag; +=Kalshi leads, -=Polymarket leads)")
    out.append(f"  median best lag: {np.median(best_lags):+.1f} min   mean: {np.mean(best_lags):+.2f} min")
    out.append(f"  Kalshi leads: {lead_k} ({lead_k/n:.0%})   "
               f"Polymarket leads: {lead_p} ({lead_p/n:.0%})   simultaneous: {sync} ({sync/n:.0%})")
    mean_cf = np.nanmean(np.array(corr_stack), axis=0)
    peak = lags[int(np.nanargmax(mean_cf))]
    out.append(f"  aggregate mean cross-correlation peaks at lag {peak:+d} min "
               f"(corr={np.nanmax(mean_cf):.3f})")
    out.append("")

    # Granger summary
    gc = Counter(r["granger_class"] for r in results)
    out.append(f"GRANGER CAUSALITY (maxlag={args.granger_lag} min, alpha=0.05; predictive precedence, NOT causation)")
    for k in ("kalshi_leads", "poly_leads", "bidirectional", "none"):
        out.append(f"  {k:<14}: {gc.get(k,0)} ({gc.get(k,0)/n:.0%})")
    out.append("  NOTE: 700-way multiple testing — treat single-pair p-values as descriptive.")
    out.append("")

    # by league
    out.append("by league (cross-corr median best lag, min):")
    for lg in sorted({r["league"] for r in results}):
        ls = best_lags[[i for i, r in enumerate(results) if r["league"] == lg]]
        out.append(f"  {lg:<4} n={len(ls):<4} median={np.median(ls):+.1f}  "
                   f"kalshi_leads={int(np.sum(ls>0))} poly_leads={int(np.sum(ls<0))}")

    summary = "\n".join(out)
    Path(config.ARTIFACTS_DIR / "phase2_summary.txt").write_text(summary, encoding="utf-8")
    print(summary)

    # CSV
    with (config.ARTIFACTS_DIR / "leadlag_pairs.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader(); w.writerows(results)

    # Plots
    plt.figure(figsize=(8, 5))
    plt.hist(best_lags, bins=range(-args.max_lag, args.max_lag + 2), edgecolor="black", align="left")
    plt.axvline(0, color="red", ls="--", lw=1)
    plt.title("Cross-correlation peak lag per game  (+ = Kalshi leads)")
    plt.xlabel("best lag (minutes)"); plt.ylabel("games")
    plt.tight_layout(); plt.savefig(config.ARTIFACTS_DIR / "leadlag_hist.png", dpi=110); plt.close()

    plt.figure(figsize=(8, 5))
    plt.plot(lags, mean_cf, marker="o")
    plt.axvline(0, color="red", ls="--", lw=1)
    plt.title("Mean cross-correlation function across games")
    plt.xlabel("lag (minutes; + = Kalshi leads)"); plt.ylabel("mean corr of returns")
    plt.tight_layout(); plt.savefig(config.ARTIFACTS_DIR / "leadlag_xcorr.png", dpi=110); plt.close()
    print(f"\nwrote leadlag_pairs.csv, leadlag_hist.png, leadlag_xcorr.png to {config.ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
