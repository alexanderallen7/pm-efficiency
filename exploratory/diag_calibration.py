"""Diagnostics for the Phase-4 calibration questions:
  Q1 moneyline Brier by league + favorite-heaviness + skill score
  Q2 is 24h really more accurate than pre-game? (paired test, common sample)
  Q3 high-bin reliability counts (the ~0.8 Kalshi-vs-Poly gap)
  Q4 low-priced spread/total YES rate: quote-width (errors-in-variables) test
"""
import sqlite3
import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

conn = sqlite3.connect("data/pm.db")

SNAP = """
SELECT mp.pair_id, mp.market_type, mp.league,
  CASE WHEN m.result='yes' THEN 1 ELSE 0 END y,
  (SELECT p.price   FROM price_point p WHERE p.market_ref=mp.kalshi_ref AND p.source='kalshi_candlestick' AND p.ts<=pm.game_time-:off ORDER BY p.ts DESC LIMIT 1) k,
  (SELECT p.yes_bid FROM price_point p WHERE p.market_ref=mp.kalshi_ref AND p.source='kalshi_candlestick' AND p.ts<=pm.game_time-:off ORDER BY p.ts DESC LIMIT 1) kb,
  (SELECT p.yes_ask FROM price_point p WHERE p.market_ref=mp.kalshi_ref AND p.source='kalshi_candlestick' AND p.ts<=pm.game_time-:off ORDER BY p.ts DESC LIMIT 1) ka,
  (SELECT p.price   FROM price_point p WHERE p.market_ref=mp.poly_ref   AND p.source='poly_prices_history' AND p.ts<=pm.game_time-:off ORDER BY p.ts DESC LIMIT 1) p
FROM matched_pair mp
JOIN market pm ON pm.platform='polymarket' AND pm.native_id=mp.poly_market_id
JOIN market m  ON m.platform='kalshi'     AND m.native_id=mp.kalshi_ticker
WHERE pm.game_time IS NOT NULL AND m.result IN ('yes','no')
"""


def brier(p, y):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def snap(off):
    return pd.read_sql_query(SNAP, conn, params={"off": off}).dropna(subset=["k", "p"])


df = snap(0)
ml = df[df.market_type == "moneyline"]

print("Q1  MONEYLINE Brier by league + favorite-heaviness")
clim = ml.y.mean() * (1 - ml.y.mean())
print(f"  overall base={ml.y.mean():.3f} climatology={clim:.4f} "
      f"Brier_k={brier(ml.k, ml.y):.4f} skill={1-brier(ml.k,ml.y)/clim:+.1%}")
for lg, g in ml.groupby("league"):
    fav = np.maximum(g.k, 1 - g.k)
    print(f"  {lg:<4} n={len(g):<4} base={g.y.mean():.3f} Brier_k={brier(g.k,g.y):.4f} "
          f"clim={g.y.mean()*(1-g.y.mean()):.4f} "
          f"fav>60%={np.mean(fav>0.6):.0%} fav>70%={np.mean(fav>0.7):.0%}")

print("\nQ2  is 24h more accurate than pre-game? (paired, common moneyline sample)")
a, b = snap(86400), snap(0)
a = a[a.market_type == "moneyline"].set_index("pair_id")
b = b[b.market_type == "moneyline"].set_index("pair_id")
common = a.index.intersection(b.index)
a, b = a.loc[common], b.loc[common]
se24, sepre = (a.k - a.y) ** 2, (b.k - b.y) ** 2
print(f"  n={len(common)}  Brier 24h={brier(a.k,a.y):.4f}  pre-game={brier(b.k,b.y):.4f}  "
      f"diff={brier(b.k,b.y)-brier(a.k,a.y):+.4f}")
try:
    _, pv = wilcoxon(se24, sepre)
    print(f"  paired Wilcoxon (24h SE vs pre-game SE): p={pv:.3f} -> "
          f"{'NS (noise)' if pv>0.05 else 'significant'}")
except ValueError as e:
    print("  wilcoxon n/a", e)

print("\nQ3  moneyline reliability high bins: counts per platform")
edges = np.linspace(0, 1, 11)
for name, col in (("Kalshi", "k"), ("Poly", "p")):
    idx = np.clip(np.digitize(ml[col], edges) - 1, 0, 9)
    print(f"  {name}:")
    for bb in range(6, 10):
        m = idx == bb
        if m.any():
            print(f"     [{edges[bb]:.1f}-{edges[bb+1]:.1f}] n={m.sum():<3} "
                  f"mean_pred={ml[col][m].mean():.3f} obs={ml.y[m].mean():.3f}")

print("\nQ4  low-priced spread/total: quote-width (errors-in-variables) test")
for t in ("spread", "total"):
    g = df[df.market_type == t].copy()
    g["w"] = g.ka - g.kb
    lowall = g[(g.k >= 0.15) & (g.k < 0.35)]
    tight = lowall[lowall.w <= 0.05]
    wide = lowall[lowall.w > 0.05]
    print(f"  {t}: low-priced (0.15-0.35) contracts, observed YES rate")
    print(f"     ALL    n={len(lowall):<4} mean_price={lowall.k.mean():.3f} obs_YES={lowall.y.mean():.3f}")
    print(f"     TIGHT  (width<=0.05) n={len(tight):<4} mean_price={tight.k.mean():.3f} obs_YES={tight.y.mean():.3f}")
    print(f"     WIDE   (width> 0.05) n={len(wide):<4} mean_price={wide.k.mean():.3f} obs_YES={wide.y.mean():.3f}")
    print(f"     median quote width on these alt-lines: {g.w.median():.3f}")
