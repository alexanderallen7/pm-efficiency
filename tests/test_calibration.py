import numpy as np

from src import calibration as cal


def test_brier_known_values():
    # perfect forecasts -> 0; worst-case -> 1
    assert cal.brier_score([1, 0, 1], [1, 0, 1]) == 0.0
    assert cal.brier_score([0, 1], [1, 0]) == 1.0
    assert abs(cal.brier_score([0.5, 0.5], [1, 0]) - 0.25) < 1e-12


def test_reliability_and_ece_perfect_calibration():
    # Construct data that is calibrated by design: for each bin center q,
    # a q-fraction of outcomes are 1.
    rng = np.random.default_rng(0)
    ps, ys = [], []
    for q in np.linspace(0.05, 0.95, 10):
        n = 2000
        ps += [q] * n
        ys += list((rng.random(n) < q).astype(int))
    rc = cal.reliability_curve(ps, ys, n_bins=10)
    # observed freq should track mean predicted within sampling noise
    assert (np.abs(rc["mean_pred"] - rc["obs_freq"]) < 0.05).all()
    assert cal.ece(ps, ys, n_bins=10) < 0.02


def test_ece_detects_miscalibration():
    # Forecast 0.9 but event never happens -> large ECE.
    p = [0.9] * 100
    y = [0] * 100
    assert cal.ece(p, y, n_bins=10) > 0.8


def test_reliability_curve_columns():
    rc = cal.reliability_curve([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1], n_bins=5)
    assert set(rc.columns) == {"bin_lo", "bin_hi", "mean_pred", "obs_freq", "count"}
    assert rc["count"].sum() == 4
