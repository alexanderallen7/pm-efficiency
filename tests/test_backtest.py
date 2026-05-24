import numpy as np
import pandas as pd

from src import backtest


def _df(rows):
    return pd.DataFrame(rows, columns=["pair_id", "market_type", "bucket",
                                       "spread", "round_trip_cost"])


def test_enters_first_signal_and_locks_profit():
    # pair 1: gap clears cost at the 2nd bucket; pair 2: never clears.
    df = _df([
        (1, "moneyline", 100, 0.005, 0.010),   # gap < cost
        (1, "moneyline", 200, 0.030, 0.010),   # gap > cost -> enter here
        (1, "moneyline", 300, 0.050, 0.010),
        (2, "total", 100, 0.004, 0.010),
        (2, "total", 200, 0.006, 0.010),
    ])
    tr = backtest.simulate(df, exec_cost_per_leg=0.0)
    p1 = tr[tr.pair_id == 1].iloc[0]
    assert p1["entered"] == 1
    assert p1["entry_bucket"] == 200
    assert abs(p1["profit"] - (0.030 - 0.010)) < 1e-12   # locked = gap - fees
    p2 = tr[tr.pair_id == 2].iloc[0]
    assert p2["entered"] == 0 and p2["profit"] == 0.0


def test_exec_cost_erodes_and_blocks_entry():
    df = _df([(1, "spread", 100, 0.030, 0.010)])
    # with 1c/leg => total cost 0.010 + 0.020 = 0.030, gap 0.030 not strictly greater
    tr = backtest.simulate(df, exec_cost_per_leg=0.01)
    assert tr.iloc[0]["entered"] == 0
    # with 0.5c/leg => cost 0.020, profit = 0.030 - 0.010 - 0.010 = 0.010
    tr2 = backtest.simulate(df, exec_cost_per_leg=0.005)
    assert abs(tr2.iloc[0]["profit"] - 0.010) < 1e-12


def test_summarize():
    df = _df([(1, "moneyline", 100, 0.030, 0.010), (2, "total", 100, 0.001, 0.010)])
    s = backtest.summarize(backtest.simulate(df))
    assert s["pairs"] == 2 and s["entered"] == 1 and s["pct_entered"] == 50.0
    assert abs(s["total_profit"] - 0.020) < 1e-12
