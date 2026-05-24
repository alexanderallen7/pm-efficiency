import datetime as dt

from src import config


def test_kalshi_fee_peaks_at_half():
    assert config.kalshi_fee_per_share(0.5) == 0.07 * 0.25
    # symmetric and smaller toward the extremes
    assert config.kalshi_fee_per_share(0.1) < config.kalshi_fee_per_share(0.5)
    assert abs(config.kalshi_fee_per_share(0.2) - config.kalshi_fee_per_share(0.8)) < 1e-12
    assert config.kalshi_fee_per_share(0.5, taker=False) == 0.0175 * 0.25


def test_polymarket_fee_is_date_aware():
    before = config.POLY_SPORTS_FEE_START - dt.timedelta(days=1)
    after = config.POLY_SPORTS_FEE_START + dt.timedelta(days=1)
    assert config.polymarket_fee_per_share(0.5, when=before) == 0.0
    assert config.polymarket_fee_per_share(0.5, when=after) == 0.03 * 0.25
    assert config.polymarket_fee_per_share(0.5, when=after, taker=False) == 0.0


def test_round_trip_cost():
    after = config.POLY_SPORTS_FEE_START + dt.timedelta(days=1)
    before = config.POLY_SPORTS_FEE_START - dt.timedelta(days=1)
    rt_after = config.round_trip_cost(0.5, 0.5, when=after)
    assert abs(rt_after - (0.07 * 0.25 + 0.03 * 0.25)) < 1e-12
    # Pre-cutoff, the Polymarket leg is free, so the round trip is cheaper.
    assert config.round_trip_cost(0.5, 0.5, when=before) < rt_after
