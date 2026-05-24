# Cross-Platform Sports Prediction-Market Efficiency Study

[![CI](https://github.com/alexanderallen7/pm-efficiency/actions/workflows/ci.yml/badge.svg)](https://github.com/alexanderallen7/pm-efficiency/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)

How efficiently do Polymarket and Kalshi price the same real-world sports events?
This project finds sports markets that exist on both platforms with identical
resolution, pulls the full price history of each, and compares how the two venues
price the same outcome against each other.

It's complete end to end: a matching layer, four analysis phases (spread and
convergence, lead-lag, the writeup, and calibration), and on top of those a
robustness pack and an arbitrage backtest.

## Results at a glance

8,285 matched binary outcomes across 700 games (MLB, NHL, and NBA over a 40-day
window in 2026), with zero errors under an independent audit. Every angle points
the same way: the two venues price these markets almost identically.

| question | finding |
|---|---|
| How tightly do they agree? | Median spread 0.5¢, mean 1.1¢ (95% CI [1.07, 1.20]). Holds steady as the liquidity cut rises from $5k to $100k. |
| Does the gap close toward tip-off? | Yes. Mean spread falls from about 4.5¢ a week out to a 0.5¢ floor 3 to 12 hours before the game, with a small final-hour tail. |
| Which platform moves first? | Neither. One-minute returns line up at lag 0 (corr 0.86), and 99% of games move at the same time. |
| Does one platform price games better? | No. Moneyline Brier 0.2438 vs 0.2440; the difference's 95% CI [-0.0009, +0.0004] straddles zero (Wilcoxon p=0.91). There's genuine skill in NBA (Brier 0.212 vs 0.241 climatology) and almost none in MLB (games are near coin-flips), but that's a property of the sport, and it looks the same on both venues. |
| Is there a tradeable arbitrage? | No. An idealized, fee-aware arb has a median locked edge of about 0.8¢; the larger mean is a stale-snapshot tail, and a 1¢/leg execution cost wipes out more than half the opportunities. |

<p align="center">
<img src="artifacts/convergence.png" width="48%"> <img src="artifacts/leadlag_xcorr.png" width="48%"><br>
<img src="artifacts/reliability.png" width="40%"> <img src="artifacts/example_path.png" width="55%"><br>
<em>Spread converges toward resolution · returns move together (lag 0) · both platforms sit on the calibration diagonal · an example matched pair tracking across a 175-hour market.</em>
</p>

Every number here reproduces from the committed `artifacts/` folder (CSVs, plots,
and phase summaries). The method and the caveats are spelled out below.

## What's here

- Thin, cached, read-only clients for the Kalshi and Polymarket public APIs.
  Every response is cached to `data/cache/`, so the whole pipeline replays offline
  after one online run.
- Market metadata stored in SQLite (`data/pm.db`), schema in `sql/schema.sql`.
- A conservative matcher that pairs the same game across both platforms for three
  full-game market types: moneyline, spread, and total.

Current matched set (40-day window, May 2026):

| type | pairs |
|------|------:|
| moneyline | 700 |
| spread | 3,291 |
| total | 4,294 |
| all | 8,285 |

Leagues are MLB, NHL, and NBA (NFL was in its offseason). Every pair is an exact
match on `league + game-date + both teams + market-type + line`, confidence 0.99.

## How the matching works

The guiding principle is precision over recall: I would much rather match fewer
pairs correctly than match many loosely and pollute the analysis. A matched pair
is one binary outcome whose YES side resolves on the same condition on both
platforms (the same team winning, the same team covering the same margin, or Over
the same total), so the two price series are directly comparable.

The safeguards (see `src/matcher.py`, `src/parsing.py`, `src/teams.py`):

- Only full-game markets are allowed through a whitelist. Halves and quarters,
  MLB first-5-innings, team totals, player props, playoff-series-level markets,
  and spring training are all excluded.
- Team identity comes from Kalshi ticker codes (`...-NYK`, `...-AZ`, `...-LAA`)
  and the event-ticker team blob. These disambiguate two-team cities (New York,
  Los Angeles, Chicago) that a bare city name cannot. Anything ambiguous resolves
  to nothing and the pair is dropped.
- Spreads and totals require an exact line match, with the favored (negative-line)
  side aligned to Kalshi's "wins by over L" framing.
- Doubleheaders and duplicates are dropped unless game time separates them cleanly.
- The match key has to be derived independently on each platform, so a parsing
  mistake fails to match rather than inventing a false pair.

You can eyeball the matches in `artifacts/matched_pairs_validation.txt` and
`artifacts/matched_pairs.csv`.

## Phase 1: spread, convergence, and fee-aware tradeability

The spread is `|Kalshi_mid - Polymarket|` in probability units. Both sides price
the same YES condition, so this is direct cross-platform disagreement. Kalshi
buckets with a quote wider than 0.15 (no real two-sided market) are dropped.
Computed over 2,637 liquid pairs with contemporaneous data.

- The two platforms agree tightly: median spread 0.5¢, mean 1.1¢, p90 2¢, p99
  about 10¢. Moneyline runs a touch wider (median 1.0¢) than spreads and totals.
- The gap converges toward resolution (`artifacts/convergence.png`): mean spread
  falls from about 4.5¢ a week out to a 0.5¢ median floor 3 to 12 hours before the
  game. Then the mean ticks back up in the final hour while the median stays flat,
  which is a fat tail of late, game-specific disagreement rather than the whole
  market widening.
- The fee-aware tradeability number is an upper bound. 78.6% of pairs had a gap
  bigger than round-trip fees at some hourly observation (93% for moneyline), but
  the median window is only about 2 hours and it uses mid prices. It ignores
  Polymarket's bid/ask execution cost (the price history exposes no book), so the
  real capturable opportunity is much smaller. This is not "78% arbable."

Artifacts: `phase1_summary.txt`, `spread_by_{type,league}.csv`, `convergence.csv`,
`tradeability_by_type.csv`, and the `spread_distribution`, `convergence`, and
`example_path` plots.

Limitations: Kalshi price is the bid/ask mid while Polymarket is the CLOB series
price, a mild definitional mismatch. Tradeability is a ceiling, not a backtest.
The liquidity filter (volumeClob at least $5k) drops thin alt-lines by design. The
data is hourly, so sub-hour and in-game divergence isn't captured here.

## Phase 2: lead-lag

Which platform moves first? I cross-correlate one-minute returns and run
bidirectional Granger causality on minute-level series pulled for the 48-hour
window around each game (`scripts/fetch_prices_minute.py`).

- They move together. The cross-correlation peaks at lag 0 (mean contemporaneous
  corr 0.86), the median best lag is 0 minutes, 99% of games are simultaneous, and
  the mean cross-correlation function is symmetric about zero
  (`artifacts/leadlag_xcorr.png`). Neither platform systematically leads at the
  resolution this data can support.
- Granger doesn't discriminate here (98% of pairs come back "bidirectional"),
  which is what synchronous, mutually-predictive series produce. I report it but
  don't read direction into it.

A lead that turned out to be an artifact. A first pass reported a clean, unanimous
"Kalshi leads Polymarket by +1 minute" in 85% of games. It was an artifact of
timestamping: Kalshi candlesticks are stamped at the minute's end, while
Polymarket's price history returns roughly one-second ticks, and mixing the two on
a raw grid manufactures a one-bar lead. The diagnostic
(`exploratory/diag_leadlag_ts.py`) shows the "lead" tracking the timestamp shift
(push Kalshi back 60 seconds and it becomes a +2 minute "lead" in 100% of games),
then disappearing once both series are resampled to the same minute convention
(lag 0, 1%). The headline would have been false, so it's documented rather than
buried.

Limitations: Kalshi only publishes one-minute bars, so sub-minute lead-lag simply
can't be identified from this data. The synchronous result means "no lead of a
minute or more," not "no lead at any timescale." Granger is predictive precedence,
not causation, and with 690 pairs the single-pair p-values are descriptive only.
This is scoped to moneyline, the cleanest single series; spreads and totals are an
extension.

## Phase 4: calibration

Do the prices match reality? I take each platform's pre-game price as a
probability forecast of the realized outcome (Kalshi settlement is the ground
truth), on the 2,354 matched outcomes that have a pre-game price on both sides.

The headline, on the 499 moneyline games: both platforms are well-calibrated and
statistically indistinguishable. Brier 0.2438 for Kalshi vs 0.2440 for Polymarket,
ECE 0.028 and 0.019, and a paired Wilcoxon test on per-game squared errors gives
p=0.91. The reliability curves hug the diagonal (`artifacts/reliability.png`).
Skill over climatology (0.2499) is modest because these are competitive games
priced near 50/50, and neither venue prices them better than the other.

Calibration is reported on moneyline, which is the canonical "probability the team
wins" forecast. Spread and total Brier scores are in `calibration_by_type.csv` but
I deliberately don't treat them as a platform-quality claim, because their
reliability is dominated by regression dilution. Those alt-lines are thinly and
imprecisely priced (corr between price and outcome is about 0.05 for spreads,
versus a near-diagonal moneyline), so the price is a noisy estimate of the true
probability. Binning on a noisy estimate flattens the curve: low prices resolve
higher than they "should," high prices resolve lower, both pulled toward the 0.5
base rate. Both platforms show the exact same attenuation, so it isn't a
platform-quality signal. The quotes are tight (about 1¢), so this is genuine
pricing noise on thin lines, not a stale-quote artifact. See
`exploratory/diag_calibration.py`.

Limitations: the pre-game snapshot is at hourly resolution and uses Polymarket's
game-start time as the reference (some of those are only date-granular). Outcomes
assume both platforms resolved identically, which holds by the matching design.
And observations from the same game are correlated across market types.

## Robustness (`scripts/analyze_robustness.py`)

- Confidence intervals. Spread median 0.50¢, mean 1.13¢ (95% CI [1.07, 1.20],
  cluster-bootstrapped by pair). The moneyline Brier difference (Kalshi minus
  Polymarket) has a 95% CI of [-0.0009, +0.0004], which contains zero, so the two
  are statistically indistinguishable rather than just visually close.
- Liquidity sensitivity. Raising the Polymarket volume cut from $5k to $20k to
  $100k leaves the spread (median 0.5-1.0¢, mean about 1.1-1.2¢) and the
  fee-clearing rate (79-85%) basically unchanged, so the findings aren't an
  artifact of where I set the cutoff.
- Calibration skill by league (`artifacts/calibration_by_league.png`): NBA 11.8%
  Brier skill, NHL 5.9%, MLB 0.4%. That matches the known predictability ordering
  of these sports and explains why the pooled Brier sits near climatology.

## Arbitrage backtest (`scripts/analyze_backtest.py`)

This is an idealized cross-platform arb: when the two P(YES) prices disagree, buy
YES on the cheaper venue and NO on the dearer one. Exactly one leg pays out at
resolution, so the position is outcome-independent and the locked profit is
`gap - round-trip fees - 2 * exec_cost`. It enters once per pair at the first
hourly bucket that clears total cost and holds to resolution.

| exec cost / leg | pairs entered | median locked edge | note |
|---|--:|--:|---|
| 0¢ | 79% | 0.76¢ | the 4.3¢ mean is a stale-snapshot tail, not capturable |
| 0.5¢ | 45% | 2.5¢ | survivorship: only the big gaps clear the higher bar |
| 1¢ | 34% | 4.1¢ | more than half the opportunities are gone |

The honest reading: the typical locked edge is sub-cent. The fat right tail comes
from large hourly-snapshot gaps that aren't simultaneously executable (Kalshi mid
against the Polymarket series price during fast or in-game moves). Once you add
realistic frictions there's no standalone arbitrage edge, which is exactly what
two efficient, tightly-coupled venues should look like. It's an upper bound, not a
live strategy.

## Fees (`src/config.py`)

Both platforms charge `rate * p * (1 - p)` per share. Kalshi taker rate is 0.07
(maker 0.0175). Polymarket sports taker rate is 0.03, makers free, and it's
date-aware: sports taker fees started 2026-03-30, so trades before that date are
modeled as fee-free. A cross-platform gap smaller than the round-trip cost isn't
an edge. All of this lives in one place so a reviewer can change a number and
re-run the study.

## Repo structure

```
src/            modules: API clients, matcher, parsing, teams, storage,
                config (fees + as-of anchor), price ingest, analysis, leadlag,
                calibration, stats (bootstrap), backtest
scripts/        the pipeline: build_matches, fetch_prices[_minute], audit_matches,
                analyze_phase1/2/4, analyze_robustness, analyze_backtest
sql/            schema.sql and aligned.sql (the SQL aggregation layer)
tests/          pytest: matcher, parsing, teams, fees, leadlag, calibration,
                stats, backtest (38 tests)
artifacts/      committed results: CSVs, plots, phase summaries, matched pairs
exploratory/    one-off API-probe and diagnostic scripts, kept for provenance
data/           pm.db and cache/ (both gitignored, see below)
```

## Reproduce

```bash
make setup          # install deps into ./.venv
make all            # full online run: pull, match, price, analyze, audit, test
# or step by step:
make match              # ingest market metadata and build the matched set
make prices prices-min  # pull hourly and 1-min price history
make phase1 phase2 phase4   # spread, lead-lag, calibration into artifacts/
make robustness backtest    # CIs, sensitivity, arbitrage backtest
make rematch            # re-match from cache only, no network
make audit test
```

A note on reproducibility and size. Every API response is cached to
`data/cache/`, and the analysis window is anchored to a fixed `config.AS_OF_DATE`
rather than "now," so the request params (and therefore the cache keys) are stable
and the pipeline replays deterministically offline. The cache (about 765 MB across
9k files) and `data/pm.db` (about 1.2 GB) are gitignored; the committed
`artifacts/` are the inspectable results. To rebuild from scratch, run `make data`
once online to repopulate the cache, then everything else runs offline. One
caveat: the oldest Kalshi candlestick data can age out of the public API over time.

## Possible extensions

The natural next steps, roughly in order of value:

- A longer, multi-season window across more leagues. This one is 40 days and
  MLB-heavy, which is the main thing capping the statistical power.
- Order-book or tick data instead of one-minute bars, which would let the lead-lag
  question be answered at the sub-minute scale where it actually lives.
- A real execution model (depth-weighted fills, slippage) to turn the idealized
  backtest into something closer to live PnL.

## Sources (API and fee docs, fetched 2026-05-24)

- Kalshi API: <https://docs.kalshi.com> · fees: <https://help.kalshi.com/trading/fees>
- Polymarket API: <https://docs.polymarket.com> · fees: <https://docs.polymarket.com/trading/fees>
