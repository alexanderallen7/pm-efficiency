# Cross-Platform Sports Prediction-Market Efficiency Study

[![CI](https://github.com/alexanderallen7/pm-efficiency/actions/workflows/ci.yml/badge.svg)](https://github.com/alexanderallen7/pm-efficiency/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)

How efficiently do **Polymarket** and **Kalshi** price the *same* real-world sports
event relative to each other? This repo matches sports markets that exist on both
platforms with identical resolution, pulls both price histories, and analyzes the
cross-platform pricing relationship.

**Status:** complete — matching layer + **Phases 1–4** (spread/convergence/fees,
lead-lag, writeup, calibration) plus a robustness pack and an arbitrage backtest.

## Results at a glance

**8,285 matched binary outcomes across 700 games** (MLB/NHL/NBA, 40-day window in
2026), 0 errors under independent audit. The story across every angle is the same:
**the two venues price the same sports markets almost identically.**

| question | finding |
|---|---|
| How tightly do they agree? | **Median spread 0.5¢**, mean 1.1¢ (95% CI [1.07, 1.20]); stable as the liquidity cut rises $5k→$100k. |
| Does the gap close toward tip-off? | **Yes** — mean spread ~4.5¢ a week out → ~0.5¢ floor 3–12h pre-game, with a small final-hour tail. |
| Which platform moves first? | **Neither.** 1-min returns cross-correlate at **lag 0** (corr 0.86), 99% of games simultaneous. |
| Does one platform price games better? | **No.** Moneyline Brier 0.2438 vs 0.2440; difference 95% CI [−0.0009, +0.0004] contains 0 (Wilcoxon p=0.91). Real skill exists in **NBA** (Brier 0.212 vs 0.241 climatology) but ~none in **MLB** (near coin-flips) — a sport property, identical on both venues. |
| Is there a tradeable arbitrage? | **No.** An idealized mid-to-mid, fee-aware arb has a *median* locked edge of ~0.8¢; the larger mean is a stale-snapshot tail, and a 1¢/leg execution haircut removes >half the opportunities. |

<p align="center">
<img src="artifacts/convergence.png" width="48%"> <img src="artifacts/leadlag_xcorr.png" width="48%"><br>
<img src="artifacts/reliability.png" width="40%"> <img src="artifacts/example_path.png" width="55%"><br>
<em>Spread converges to resolution · returns move synchronously (lag 0) · both platforms calibrated on the diagonal · an example matched pair tracking across a 175h market.</em>
</p>

*Every number reproduces from the committed `artifacts/` (CSVs, plots, phase
summaries). Method and caveats are detailed below.*

## What works today

- Thin, **cached** read-only clients for the Kalshi and Polymarket public APIs.
  Every API response is cached to `data/cache/`, so the pipeline is fully
  reproducible offline after one online run.
- Market metadata landed in **SQLite** (`data/pm.db`); schema in `sql/schema.sql`.
- A conservative, high-precision **matcher** pairing the same game across both
  platforms for three full-game market types: **moneyline, spread, total**.

### Current matched set (40-day window, May 2026)

| type | pairs |
|------|------:|
| moneyline | 700 |
| spread | 3,291 |
| total | 4,294 |
| **total** | **8,285** |

Leagues: MLB, NHL, NBA (NFL is offseason). All pairs are exact-key matches
(`league + game-date + both teams + market-type + line`), confidence 0.99.

## Matching design (precision over recall)

A matched pair is **one binary outcome** whose YES side resolves on the *same*
condition on both platforms (same team winning / same team covering the same
margin / Over the same total), so the two price series are directly comparable.

Safeguards (see `src/matcher.py`, `src/parsing.py`, `src/teams.py`):

- **Whitelist only full-game markets.** Excluded: halves/quarters, MLB first-5-innings,
  team totals, player props, playoff-*series*-level markets, spring training.
- **Team identity from Kalshi ticker codes** (`…-NYK`, `…-AZ`, `…-LAA`) and the
  event-ticker team-blob, which disambiguate two-team cities that bare city names
  (NY/LA/Chicago) cannot. Ambiguous names resolve to `None` and the pair is dropped.
- **Exact line matching** for spreads/totals; the favored (negative-line) side is
  aligned to Kalshi's "wins by over L" framing.
- **Doubleheaders / duplicates dropped** unless game time disambiguates them.
- A match requires the key to be derived **independently** on each platform, so a
  parsing error fails to match rather than producing a false pair.

Eyeball-verify the matches in `artifacts/matched_pairs_validation.txt` /
`artifacts/matched_pairs.csv`.

## Phase 1 findings (40-day window; 2,637 liquid pairs with contemporaneous data)

Spread = `|Kalshi_mid − Polymarket|`, in probability units. Both sides price the
same YES condition, so this is direct cross-platform disagreement. Kalshi
buckets with a quote width > 0.15 (no real two-sided market) are dropped.

- **The two platforms agree tightly.** Median spread **0.5¢**, mean **1.1¢**;
  p90 2¢, p99 ~10¢. Moneyline is slightly wider (median 1.0¢) than spread/total.
- **Convergence is clear** (`artifacts/convergence.png`): mean spread falls from
  ~4.5¢ a week out to a ~0.5¢ median floor 3–12h before resolution — then the
  *mean* rises again in the final hour (to ~1.5¢) while the median stays flat,
  i.e. a fat tail of late, game-specific disagreement rather than broad widening.
- **Fee-aware tradeability is an UPPER BOUND.** 78.6% of pairs had a gap exceeding
  round-trip *fees* at some hourly observation (moneyline 93%), but the median
  tradeable window is only ~2h and these use mid prices. The figure ignores
  Polymarket's bid/ask execution cost (prices-history exposes no book), so real
  capturable opportunity is materially lower — do not read this as "78% arbable".

Artifacts: `phase1_summary.txt`, `spread_by_{type,league}.csv`, `convergence.csv`,
`tradeability_by_type.csv`, and PNGs (`spread_distribution`, `convergence`, `example_path`).
Reproduce with `python scripts/fetch_prices.py && python scripts/analyze_phase1.py`.

### Known limitations (Phase 1)
- Kalshi price is the bid/ask **mid**; Polymarket is the CLOB series price — a mild
  definitional mismatch (mid vs last/mid).
- Tradeability omits Polymarket execution cost and assumes hourly snapshots are
  attainable prices; it is a ceiling, not a backtest.
- Liquidity filter (volumeClob ≥ $5k) excludes thin alt-lines by design.
- Hourly granularity; sub-hour divergence (esp. live, in-game) is not captured here.

## Phase 2 findings — lead-lag (690 liquid moneyline games, 1-min returns)

Which platform moves first? Cross-correlation of 1-minute returns plus
bidirectional Granger causality, on minute-level price series pulled for the
48h window around each game (`scripts/fetch_prices_minute.py`).

- **They move synchronously.** Cross-correlation peaks at **lag 0** (mean
  contemporaneous corr **0.86**), median best lag **0 min**, 99% of games
  simultaneous, and the mean cross-correlation function is symmetric about 0
  (`artifacts/leadlag_xcorr.png`). **Neither platform systematically leads** at
  the resolution the data supports.
- **Granger is non-discriminating here** (98% of pairs test "bidirectional"),
  which is exactly what synchronous, mutually-predictive series produce — so we
  report it but do not read direction into it.

### A spurious lead we caught and killed (why the method matters)
A naïve alignment reported a clean, unanimous "**Kalshi leads Polymarket by +1
min**" in 85% of games. It was an **artifact**: Kalshi candlesticks are stamped
at the minute *end* while Polymarket `prices-history` returns ~1-second ticks;
mixing the two on a raw grid manufactures a one-bar lead. The diagnostic
(`exploratory/diag_leadlag_ts.py`) shows the "lead" tracking the timestamp shift
(Kalshi −60s → +2 min "lead", 100%) and vanishing entirely once both series are
resampled to a symmetric minute convention (→ lag 0, 1%). The headline finding
("Kalshi leads!") would have been false. This is documented rather than hidden
(`exploratory/diag_leadlag_ts.py`).

### Known limitations (Phase 2)
- **Kalshi only publishes 1-minute bars**, so sub-minute lead-lag is fundamentally
  unidentifiable from this data — the synchronous result is "no lead ≥ 1 min,"
  not "no lead at any timescale."
- Granger = predictive precedence, not causation; 690-way multiple testing makes
  single-pair p-values descriptive only.
- Kalshi price is bid/ask mid; Polymarket is the CLOB series price.
- Scoped to moneyline (cleanest single series); spreads/totals are an extension.

## Phase 4 findings — calibration (do prices match reality?)

Using each platform's **pre-game** price as a probability forecast of the
realized outcome (Kalshi settlement = ground truth), on the 2,354 matched
outcomes with pre-game prices on both sides.

- **Headline (moneyline, 499 games):** both platforms are **well-calibrated and
  statistically indistinguishable.** Brier **0.2438 (Kalshi)** vs **0.2440
  (Polymarket)**, ECE 0.028 / 0.019, paired Wilcoxon on per-game squared errors
  **p=0.91**. Reliability curves hug the diagonal (`artifacts/reliability.png`).
  Skill over climatology (0.2499) is modest because these are competitive
  playoff games priced near 50/50 — neither venue prices them better.
- **Scope note:** calibration is reported on **moneyline** (the canonical P(win)
  forecast). Spread/total Brier is in `calibration_by_type.csv` but **not** used
  as a platform-quality claim: their reliability is dominated by **regression
  dilution**. These derivative alt-lines are thinly/imprecisely priced
  (`corr(price, outcome) ≈ 0.05` for spreads vs the near-diagonal moneyline), so
  the price is a noisy estimate of the true probability — binning on it flattens
  the curve (low prices over-resolve, high prices under-resolve toward the ~0.5
  base rate). Both platforms show identical attenuation, so it is not a
  platform-quality signal. (Quotes are tight ~1¢, so this is genuine pricing
  noise on thin lines, not a stale-quote artifact — see
  `exploratory/diag_calibration.py`.)

### Known limitations (Phase 4)
- Pre-game snapshot at hourly resolution; the reference instant is Polymarket's
  game-start time (some are date-granular).
- Outcomes assume both platforms resolved identically (true by matching design).
- Per-game observations within a game are correlated across market types.

## Robustness (`scripts/analyze_robustness.py`)

- **Confidence intervals.** Spread median 0.50¢ and mean 1.13¢ (95% CI [1.07, 1.20],
  cluster-bootstrapped by pair). Moneyline Brier difference (Kalshi−Poly) 95% CI
  **[−0.0009, +0.0004]** — contains zero, so the platforms are statistically
  indistinguishable, not just close.
- **Liquidity sensitivity.** Raising the Polymarket volume cut $5k → $20k → $100k
  leaves the spread (median 0.5–1.0¢, mean ~1.1–1.2¢) and the fee-clearing rate
  (79–85%) essentially unchanged — the findings aren't an artifact of the cutoff.
- **Calibration skill by league** (`artifacts/calibration_by_league.png`): NBA
  11.8% Brier skill, NHL 5.9%, MLB 0.4% — matches the known predictability ordering
  of these sports and explains why the pooled Brier sits near climatology.

## Arbitrage backtest (`scripts/analyze_backtest.py`)

An **idealized** cross-platform arb: when the two P(YES) prices disagree, buy YES
on the cheaper venue and NO on the dearer — outcome-independent, so profit =
`gap − round-trip fees − 2·exec_cost`. Entered once per pair at the first
fee-clearing hourly bucket, held to resolution.

| exec cost / leg | pairs entered | median locked edge | note |
|---|--:|--:|---|
| 0¢ | 79% | **0.76¢** | mean (4.3¢) is a stale-snapshot tail, not capturable |
| 0.5¢ | 45% | 2.5¢ | survivorship — only big gaps clear the bar |
| 1¢ | 34% | 4.1¢ | >half the opportunities gone |

**Honest reading:** the typical locked edge is sub-cent; the fat right tail comes
from large hourly-snapshot gaps that aren't simultaneously executable (Kalshi mid
vs Polymarket series price during fast/in-game moves). After realistic frictions
there is **no standalone arbitrage edge** — exactly what two efficient,
tightly-coupled venues should show. This is an upper bound, not a live strategy.

## Fees (explicit + configurable, `src/config.py`)

Both platforms charge `rate · p · (1−p)` per share. Kalshi taker `rate = 0.07`
(maker 0.0175). Polymarket sports taker `rate = 0.03`, makers free — and **date-aware**:
sports taker fees began 2026-03-30, so trades before then are modeled as fee-free.
A cross-platform gap smaller than the round-trip cost is not an edge.

## Repo structure

```
src/            clean modules: API clients, matcher, parsing, teams, storage,
                config (fees + as-of anchor), price ingest, analysis, leadlag,
                calibration, stats (bootstrap), backtest
scripts/        the pipeline: build_matches, fetch_prices[_minute], audit_matches,
                analyze_phase1/2/4, analyze_robustness, analyze_backtest
sql/            schema.sql + aligned.sql (the SQL aggregation layer)
tests/          pytest: matcher, parsing, teams, fees, leadlag, calibration,
                stats, backtest (38 tests)
artifacts/      committed results — CSVs, plots, phase summaries, matched pairs
exploratory/    one-off API-probe + diagnostic scripts (kept for provenance)
data/           pm.db + cache/  (both gitignored — see below)
```

## Reproduce

```bash
make setup          # install deps into ./.venv
make all            # full online run: pull + match + price + analyze + audit + test
# or step by step:
make match              # ingest market metadata + build matched set
make prices prices-min  # pull hourly + 1-min price history
make phase1 phase2 phase4          # spread/lead-lag/calibration -> artifacts/
make robustness backtest           # CIs + sensitivity + arbitrage backtest
make rematch            # re-match from cache only, no network
make audit test
```

**Reproducibility & data size.** Every API response is cached to `data/cache/`,
and the analysis window is anchored to a fixed `config.AS_OF_DATE` (not "now"),
so request params — and thus cache keys — are stable and the pipeline replays
deterministically offline. The cache (~765 MB / 9k files) and `data/pm.db`
(~1.2 GB) are **gitignored**; the committed `artifacts/` are the inspectable
results. To regenerate from scratch run `make data` once online (this repopulates
the cache), then everything else runs offline. Note the oldest Kalshi candlestick
data can age out of the public API over time.

## Roadmap

1. ~~Price-history ingestion for matched pairs (Kalshi candlesticks + Polymarket CLOB).~~ ✓
2. ~~**Phase 1** — spread distribution, convergence to resolution, fee-aware tradeability.~~ ✓
3. ~~**Phase 2** — lead-lag (cross-correlation + Granger), with honest caveats.~~ ✓
4. ~~**Phase 3** — research writeup (results, plots, methodology, limitations).~~ ✓
5. ~~**Phase 4 (optional)** — calibration (Brier / reliability) per platform on the matched set.~~ ✓
6. ~~**Robustness + backtest** — bootstrap CIs, liquidity sensitivity, idealized arbitrage PnL.~~ ✓

## Sources (API + fee docs, fetched 2026-05-24)

- Kalshi API: <https://docs.kalshi.com> · fees: <https://help.kalshi.com/trading/fees>
- Polymarket API: <https://docs.polymarket.com> · fees: <https://docs.polymarket.com/trading/fees>
