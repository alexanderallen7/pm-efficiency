import numpy as np

from src import leadlag


def test_cross_correlation_recovers_injected_lag():
    # Polymarket today == Kalshi 2 minutes ago  => Kalshi leads by +2.
    rng = np.random.default_rng(0)
    kr = rng.standard_normal(400)
    pr = np.zeros_like(kr)
    pr[2:] = kr[:-2]
    lags, corrs, best_lag, best_corr = leadlag.cross_correlation(kr, pr, max_lag=10)
    assert best_lag == 2
    assert best_corr > 0.9


def test_cross_correlation_negative_lag_when_poly_leads():
    rng = np.random.default_rng(1)
    pr = rng.standard_normal(400)
    kr = np.zeros_like(pr)
    kr[3:] = pr[:-3]            # Kalshi today == Poly 3 min ago => Poly leads (-3)
    _, _, best_lag, _ = leadlag.cross_correlation(kr, pr, max_lag=10)
    assert best_lag == -3


def test_align_returns_forward_fills_and_reports_density():
    # 60s grid over a 40-minute window; both series sparse with gaps.
    base = 1_000_000
    k = [(base + 60 * m, 0.50 + 0.001 * m) for m in (0, 3, 10, 25, 40)]
    p = [(base + 60 * m, 0.49 + 0.001 * m) for m in (0, 5, 18, 33, 40)]
    a = leadlag.align_returns(k, p, freq_s=60)
    assert a is not None
    assert not np.isnan(a["k"]).any() and not np.isnan(a["p"]).any()
    assert a["n"] == len(a["grid"]) - 1
    assert 0.0 < a["k_density"] <= 1.0 and a["p_density"] > 0.0


def test_align_returns_rejects_short_overlap():
    base = 1_000_000
    k = [(base, 0.5), (base + 120, 0.5)]      # only 2 min
    p = [(base, 0.5), (base + 120, 0.5)]
    assert leadlag.align_returns(k, p, freq_s=60) is None


def test_classify_directions():
    assert leadlag.classify(0.4, 0.01) == "kalshi_leads"
    assert leadlag.classify(0.01, 0.4) == "poly_leads"
    assert leadlag.classify(0.01, 0.01) == "bidirectional"
    assert leadlag.classify(0.4, 0.4) == "none"
    assert leadlag.classify(None, None) == "none"
