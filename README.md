# Cross-Platform Sports Prediction-Market Efficiency Study

[![CI](https://github.com/alexanderallen7/pm-efficiency/actions/workflows/ci.yml/badge.svg)](https://github.com/alexanderallen7/pm-efficiency/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)

Polymarket and Kalshi both let you trade on the outcome of sports games. When the
same game shows up on both, do the two platforms agree on the price? And if they
don't, is the gap ever big enough to actually trade on?

That's what this project measures. It finds games listed on both platforms with
the exact same settlement rule, downloads the full price history from each, and
lines them up to compare. The whole thing runs end to end: it matches the markets,
then works through four questions, how far apart the prices are, which platform
moves first, whether the prices turn out to be accurate, and whether any of the
gaps are tradeable. Confidence intervals and a trading backtest sit on top.

## Results at a glance

I matched 8,285 yes/no outcomes across 700 games (MLB, NHL, and NBA, over a 40-day
window in 2026). An independent re-check found zero bad matches. The short version:
no matter which angle I looked at, the two platforms price these games almost
identically.

| question | finding |
|---|---|
| How closely do they agree? | Very closely. The typical price gap is 0.5¢ (median), and that barely moves even when I restrict to the most heavily traded markets. |
| Does the gap shrink before tip-off? | Yes. It starts around 4.5¢ a week out and tightens to about 0.5¢ in the final few hours, with a small spike right at game time. |
| Which platform moves first? | Neither. Minute-by-minute, the two move together (correlation 0.86 at zero lag), with no measurable lead either way. |
| Does one platform forecast better? | No. Their accuracy scores are a statistical tie (Brier 0.2438 vs 0.2440, p=0.91). Both are well calibrated. NBA games are more predictable than MLB ones, but that's about the sport, and it's the same on both platforms. |
| Could you arbitrage the gaps? | No. Even under generous assumptions the typical locked-in profit is under a cent, and a realistic cost of trading erases most of the opportunities. |

<p align="center">
<img src="artifacts/convergence.png" width="48%"> <img src="artifacts/leadlag_xcorr.png" width="48%"><br>
<img src="artifacts/reliability.png" width="40%"> <img src="artifacts/example_path.png" width="55%"><br>
<em>The price gap shrinks toward game time · the two platforms move together (peak at lag 0) · both sit on the calibration diagonal · one matched game tracked across its whole 175-hour life.</em>
</p>

Every number above comes straight out of the committed `artifacts/` folder (CSVs,
plots, and text summaries), and the sections below explain how each was produced
and where it falls short.

## What it does

- Two small, read-only API clients (one per platform) that cache every response
  to `data/cache/`. After one online run, the entire pipeline replays offline.
- A SQLite database (`data/pm.db`) that holds the raw pulls. The schema lives in
  `sql/schema.sql`, and the heavy aggregation is done in SQL, not hidden in pandas.
- A careful matcher that pairs up the same game across both platforms, for three
  bet types: moneyline (who wins), spread (margin), and total (combined score).

Here is the matched set from the 40-day window:

| type | pairs |
|------|------:|
| moneyline | 700 |
| spread | 3,291 |
| total | 4,294 |
| all | 8,285 |

The leagues are MLB, NHL, and NBA (NFL was in its offseason). Every pair is an
exact match on league, game date, both teams, bet type, and line, so confidence is
high (0.99) by construction.

## How the matching works

The whole thing lives or dies on the matching, so the rule throughout is to be
strict: I would much rather match fewer games correctly than match a lot of them
loosely and quietly corrupt the analysis. Each matched pair is a single yes/no bet
that settles on the exact same condition on both platforms (the same team winning,
the same team covering the same margin, or the combined score going over the same
number). That is what makes the two price series directly comparable.

The safeguards (see `src/matcher.py`, `src/parsing.py`, `src/teams.py`):

- Only full-game markets get through. Halves, quarters, MLB first-five-innings,
  team totals, player props, whole-series playoff bets, and spring training are all
  filtered out.
- Team names come from the codes baked into Kalshi's ticker (`...-NYK`, `...-AZ`,
  `...-LAA`). Those settle the ambiguity in two-team cities like New York and Los
  Angeles, where a plain city name isn't enough. Anything still ambiguous is
  thrown out rather than guessed.
- Spreads and totals have to match on the exact line, not just the teams.
- Doubleheaders and other duplicates are dropped unless the game time tells them
  cleanly apart.
- The match key is built independently on each platform and then compared, so a
  parsing slip-up causes a missed match, never a false one.

You can scan the actual matches in `artifacts/matched_pairs_validation.txt` and
`artifacts/matched_pairs.csv`.

## How far apart are the prices?

For each pair I measure the gap as `|Kalshi_price - Polymarket_price|`, in cents on
the dollar. Since both numbers are the probability of the same outcome, the gap is
a clean measure of disagreement. (I drop any Kalshi quote wider than 15¢, which
means there was no real two-sided market.) This runs over the 2,637 pairs that had
overlapping price history.

- The two platforms agree tightly. The typical gap is 0.5¢ and the average is
  1.1¢. Even the 99th percentile is only about 10¢.
- The gap closes as the game approaches (`artifacts/convergence.png`). It averages
  around 4.5¢ a week out and tightens to roughly 0.5¢ in the 3-to-12-hour window
  before tip-off. There's a small bump in the final hour, driven by a handful of
  games where late, fast-moving news briefly pulls the prices apart.
- About how tradeable that is: 79% of pairs had a gap bigger than trading fees at
  some point, which sounds like a lot. But it's an overstatement, because it uses
  midpoint prices and ignores what it actually costs to get filled. The backtest
  section below shows those gaps are mostly too small or too fleeting to capture.

Outputs: `phase1_summary.txt`, the `spread_by_type` / `spread_by_league` /
`convergence` / `tradeability_by_type` CSVs, and the `spread_distribution`,
`convergence`, and `example_path` plots.

What to keep in mind: Kalshi's price is the midpoint of its bid and ask, while
Polymarket's is its quoted series price, so they aren't defined identically. The
data is hourly, so anything faster (especially in-game) isn't captured. And the
liquidity filter ($5k minimum volume) leaves out the thinnest markets on purpose.

## Which platform moves first?

To see whether one platform leads the other, I line up minute-by-minute price
changes for the 48 hours around each game and check two things: how the two series
correlate when you shift one in time, and a Granger causality test in both
directions.

- They move together. The correlation peaks when the two series are lined up with
  no time shift at all (0.86 at lag 0), it's symmetric on either side
  (`artifacts/leadlag_xcorr.png`), and 99% of games show no lead in either
  direction. Neither platform leads, at least at the resolution this data allows.
- The Granger test agrees by not disagreeing: nearly every pair comes back
  "both directions," which is just what you'd expect from two series that move at
  the same time. So I report it but don't read a winner into it.

One result I had to throw out, which is worth flagging. My first pass confidently
said "Kalshi leads Polymarket by one minute" in 85% of games. It was a mirage. The
two feeds timestamp their data differently (Kalshi stamps each bar at the end of
the minute, Polymarket reports to the second), and mixing them on the same grid
manufactures a fake one-minute lead. The diagnostic
(`exploratory/diag_leadlag_ts.py`) shows the "lead" sliding around as you nudge the
timestamps, then vanishing once both are put on the same footing. The flashy
headline would have been wrong, so it's written up rather than hidden.

What to keep in mind: Kalshi only publishes one-minute bars, so a lead shorter than
a minute simply can't be seen here. "No lead" means no lead of a minute or more,
not no lead ever. This part is scoped to moneyline, the cleanest single series.

## Are the prices accurate?

Being close to each other isn't the same as being right, so here I check each
platform's pre-game price against what actually happened (Kalshi's official
settlement is the source of truth), across the 2,354 games with a pre-game price on
both sides.

The headline, on the 499 moneyline games: both platforms are well calibrated and
basically tied. Their accuracy scores (Brier, where lower is better) are 0.2438 for
Kalshi and 0.2440 for Polymarket, and the difference isn't statistically meaningful
(p=0.91). Plot their predicted probabilities against what actually happened and
both lines sit right on the diagonal (`artifacts/reliability.png`). The scores look
unimpressive only because these are evenly matched games priced near 50/50, where
there isn't much to forecast. Split by league it's clearer: NBA prices carry real
predictive skill, MLB games are closer to coin-flips, and NHL is in between, which
is exactly the known pecking order of those sports.

I deliberately keep this to moneyline. You can score spreads and totals the same
way (`calibration_by_type.csv`), but the result there is misleading rather than
informative: those alt-line markets are thin and loosely priced, so the price is a
noisy estimate of the true odds, and grading a noisy forecast always makes it look
worse than it is. Both platforms show the identical distortion, so it says nothing
about which one is better. Details in `exploratory/diag_calibration.py`.

What to keep in mind: the pre-game snapshot is hourly and uses Polymarket's stated
game-start time, which is sometimes only accurate to the day. And multiple bets on
the same game are correlated, which the simple counts don't adjust for.

## Robustness checks (`scripts/analyze_robustness.py`)

A few checks to make sure the headlines aren't fragile:

- Error bars. The price gap is 0.5¢ median / 1.13¢ mean, with a 95% confidence
  interval of [1.07, 1.20] (bootstrapped by game so correlated hours don't inflate
  the precision). The accuracy difference between platforms has a 95% interval of
  [-0.0009, +0.0004], which includes zero. So "tied" is a measured result, not just
  two numbers that happen to look close.
- Does the cutoff matter? Raising the minimum-volume filter from $5k to $20k to
  $100k barely changes the gap or the fee-clearing rate, so the findings aren't an
  artifact of where I drew the liquidity line.
- Accuracy by league (`artifacts/calibration_by_league.png`): NBA shows 11.8%
  skill over a naive baseline, NHL 5.9%, MLB 0.4%, matching the ordering above.

## Arbitrage backtest: is any of it tradeable? (`scripts/analyze_backtest.py`)

This simulates the obvious trade: when the two platforms disagree, buy the cheap
side on one and the other side on the other, which locks in the difference no matter
who wins. I enter once per game the first time the gap clears trading fees, and hold
to settlement. To be generous, I let it trade at midpoint prices.

| cost to trade (per side) | games it would trade | typical locked profit | what happens |
|---|--:|--:|---|
| 0¢ | 79% | 0.76¢ | the higher 4.3¢ average is a few stale data points, not real |
| 0.5¢ | 45% | 2.5¢ | only the biggest gaps survive the cost |
| 1¢ | 34% | 4.1¢ | more than half the chances are gone |

The honest read: the typical locked-in profit is under a penny on a dollar. The
average looks bigger only because of a few outliers, which come from comparing
hourly snapshots that weren't actually tradeable at the same instant. Add any
realistic cost of getting filled and the opportunity mostly disappears. In other
words, no free money, which is what you'd expect from two efficient markets that
already track each other this closely. This is a best case, not a live strategy:
the real order books aren't in the public data, so true execution costs can only
make it worse.

## Fees (`src/config.py`)

Both platforms charge `rate * p * (1 - p)` per contract. Kalshi's taker rate is
0.07 (maker 0.0175). Polymarket's sports taker rate is 0.03, with makers free, and
it's date-aware: those sports fees only started on 2026-03-30, so earlier trades
are modeled as free. A gap smaller than the round-trip cost isn't really an edge.
All of this sits in one file, so a reviewer can change a number and rerun.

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
artifacts/      committed results: CSVs, plots, summaries, the matched pairs
exploratory/    one-off probe and diagnostic scripts, kept for the record
data/           pm.db and cache/ (both gitignored, see below)
```

## Running it

```bash
make setup          # install dependencies into ./.venv
make all            # full online run: pull, match, price, analyze, audit, test
# or one step at a time:
make match              # pull market metadata and build the matched set
make prices prices-min  # pull hourly and minute-level price history
make phase1 phase2 phase4   # the three analyses, into artifacts/
make robustness backtest    # error bars, sensitivity checks, and the backtest
make rematch            # rebuild the matches from cache, no network
make audit test
```

A note on size and reproducibility. Every API response is cached, and the analysis
window is pinned to a fixed date (`config.AS_OF_DATE`) rather than "today," so the
requests, and therefore the cache, stay identical run to run and the whole pipeline
replays offline. The cache (about 765 MB) and the database (about 1.2 GB) are too
big for git, so they're ignored; the committed `artifacts/` are what you inspect
without rerunning anything. To rebuild from scratch, run `make data` once while
online to refill the cache, then everything else works offline. The one wrinkle is
that the oldest Kalshi price data can eventually drop out of the public API.

## What I'd do next

In rough order of payoff:

- Run it over a longer stretch and more leagues. This window is 40 days and
  MLB-heavy, which is the main limit on how much the numbers can say.
- Use order-book or tick data instead of one-minute bars, so the "who moves first"
  question can be answered at the speed it actually happens.
- Add a real fill model (depth and slippage) to turn the idealized backtest into
  something closer to live trading.

## Sources (API and fee docs, fetched 2026-05-24)

- Kalshi API: <https://docs.kalshi.com> · fees: <https://help.kalshi.com/trading/fees>
- Polymarket API: <https://docs.polymarket.com> · fees: <https://docs.polymarket.com/trading/fees>
