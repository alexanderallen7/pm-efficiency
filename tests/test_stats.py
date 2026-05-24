import numpy as np
import pandas as pd

from src import stats


def test_bootstrap_ci_brackets_point():
    x = np.arange(0, 101)  # median 50
    point, lo, hi = stats.bootstrap_ci(x, np.median, n_boot=1000, seed=1)
    assert point == 50
    assert lo < point < hi
    assert (hi - lo) < 25  # CI is reasonably tight for n=101, not the full range


def test_bootstrap_ci_mean_known():
    x = np.zeros(500)
    point, lo, hi = stats.bootstrap_ci(x, np.mean, n_boot=200, seed=0)
    assert point == 0.0 and lo == 0.0 and hi == 0.0  # zero variance -> degenerate CI


def test_cluster_bootstrap_ci_runs():
    df = pd.DataFrame({"pid": np.repeat(np.arange(50), 10),
                       "v": np.random.default_rng(0).normal(size=500)})
    point, lo, hi = stats.cluster_bootstrap_ci(df, "pid", "v", np.mean, n_boot=500, seed=0)
    assert lo < point < hi
