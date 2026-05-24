"""Robustness pack: confidence intervals + sensitivity checks on the headline
numbers, all from the existing cached data.

  1. Bootstrap 95% CIs: spread median (clustered by pair), and the moneyline
     Brier difference Kalshi-Polymarket (resampled by game).
  2. Liquidity-threshold sensitivity: do Phase-1 spreads hold as the volume cut
     rises ($5k -> $20k -> $100k)?
  3. Per-league moneyline calibration (Brier vs climatology) -> artifact + plot.

Usage: python scripts/analyze_robustness.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from src import analysis, calibration as cal, config, stats, storage  # noqa: E402

ART = config.ARTIFACTS_DIR
SNAP = (Path(__file__).resolve().parent / "analyze_phase4.py").read_text().split(
    "SNAP_SQL = ")[1].split('"""')[1]


def poly_volume_map(conn) -> dict:
    out = {}
    for r in conn.execute("SELECT native_id, raw_json FROM market WHERE platform='polymarket'"):
        try:
            j = json.loads(r["raw_json"])
            out[r["native_id"]] = float(j.get("volumeClob") or j.get("volumeNum") or j.get("volume") or 0)
        except Exception:  # noqa: BLE001
            out[r["native_id"]] = 0.0
    return out


def main() -> None:
    conn = storage.connect()
    conn.executescript((config.ROOT / "sql" / "aligned.sql").read_text(encoding="utf-8"))
    conn.commit()
    df = analysis.add_fee_columns(analysis.quality_filter(analysis.load(conn)))

    out = ["ROBUSTNESS PACK", "=" * 70, ""]

    # 1a. spread median CI (clustered by pair)
    pt, lo, hi = stats.cluster_bootstrap_ci(df, "pair_id", "spread", np.median, n_boot=1000)
    mpt, mlo, mhi = stats.cluster_bootstrap_ci(df, "pair_id", "spread", np.mean, n_boot=1000)
    out.append("Cross-platform spread — median & mean with 95% CI (cluster bootstrap by pair):")
    out.append(f"  all types: median {pt*100:.2f}c [{lo*100:.2f}, {hi*100:.2f}]  "
               f"mean {mpt*100:.2f}c [{mlo*100:.2f}, {mhi*100:.2f}]")
    for t, g in df.groupby("market_type"):
        p, l, h = stats.cluster_bootstrap_ci(g, "pair_id", "spread", np.median, n_boot=1000)
        out.append(f"  {t:<10} {p*100:.2f}c  [{l*100:.2f}, {h*100:.2f}]")
    out.append("")

    # 1b. moneyline Brier difference CI (resampled by game)
    pre = pd.read_sql_query(SNAP, conn, params={"off": 0}).dropna(subset=["k", "p"])
    ml = pre[pre.market_type == "moneyline"].reset_index(drop=True)
    se_diff = (ml.k - ml.y) ** 2 - (ml.p - ml.y) ** 2   # Kalshi - Poly per game
    dpt, dlo, dhi = stats.bootstrap_ci(se_diff, np.mean, n_boot=2000)
    out.append("Moneyline Brier difference (Kalshi - Polymarket), 95% CI (bootstrap by game):")
    out.append(f"  n={len(ml)}  diff={dpt:+.4f}  [{dlo:+.4f}, {dhi:+.4f}]  "
               f"=> {'CI contains 0: indistinguishable' if dlo < 0 < dhi else 'significant'}")
    out.append("")

    # 2. liquidity-threshold sensitivity
    vol = poly_volume_map(conn)
    pid_vol = {r["pair_id"]: vol.get(r["poly_market_id"], 0.0)
               for r in conn.execute("SELECT pair_id, poly_market_id FROM matched_pair")}
    df = df.assign(pvol=df["pair_id"].map(pid_vol))
    out.append("Liquidity-threshold sensitivity (Phase-1 spread, Polymarket volumeClob cut):")
    out.append(f"  {'cut':>8}{'pairs':>8}{'buckets':>9}{'median_c':>10}{'mean_c':>9}{'%>fees':>8}")
    for thr in (5000, 20000, 100000):
        g = df[df.pvol >= thr]
        if g.empty:
            continue
        ever = g.groupby("pair_id")["tradeable"].any().mean() * 100
        out.append(f"  {thr:>8}{g['pair_id'].nunique():>8}{len(g):>9}"
                   f"{g['spread'].median()*100:>10.2f}{g['spread'].mean()*100:>9.2f}{ever:>8.0f}")
    out.append("")

    # 3. per-league moneyline calibration
    out.append("Per-league moneyline calibration (pre-game, Kalshi):")
    out.append(f"  {'league':<7}{'n':>5}{'base':>7}{'Brier':>8}{'clim':>8}{'skill':>8}{'ECE':>7}")
    rows = []
    for lg, g in ml.groupby("league"):
        b = cal.brier_score(g.k, g.y)
        clim = g.y.mean() * (1 - g.y.mean())
        e = cal.ece(g.k, g.y)
        skill = 1 - b / clim if clim else 0.0
        out.append(f"  {lg:<7}{len(g):>5}{g.y.mean():>7.3f}{b:>8.4f}{clim:>8.4f}{skill:>8.1%}{e:>7.3f}")
        rows.append({"league": lg, "n": len(g), "base_rate": g.y.mean(),
                     "brier": b, "climatology": clim, "skill": skill, "ece": e})

    summary = "\n".join(out)
    (ART / "robustness_summary.txt").write_text(summary, encoding="utf-8")
    print(summary)

    cal_df = pd.DataFrame(rows)
    cal_df.to_csv(ART / "calibration_by_league.csv", index=False)

    fig, ax = plt.subplots(figsize=(7, 5))
    x = np.arange(len(cal_df))
    ax.bar(x - 0.2, cal_df["brier"], 0.4, label="market Brier")
    ax.bar(x + 0.2, cal_df["climatology"], 0.4, label="climatology (no skill)")
    ax.set_xticks(x); ax.set_xticklabels(cal_df["league"])
    ax.set_ylabel("Brier (lower = better)")
    ax.set_title("Moneyline calibration skill by league (Kalshi pre-game)")
    ax.legend()
    fig.tight_layout(); fig.savefig(ART / "calibration_by_league.png", dpi=120); plt.close(fig)
    print(f"\nwrote robustness_summary.txt, calibration_by_league.csv/.png to {ART}")


if __name__ == "__main__":
    main()
