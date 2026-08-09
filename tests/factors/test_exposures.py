"""factors.exposures: each D1 characteristic against hand-computed synthetic values."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from factors.errors import InsufficientDataError
from factors.exposures import (
    CARRY,
    MARKET,
    MOMENTUM,
    SIZE,
    carry_exposure,
    cross_sectional_exposures,
    market_beta,
    market_composite_returns,
    momentum_exposure,
    size_exposure,
)
from factors.timeseries import validate_pit_frame

from .helpers import EVAL_TS, pit_frame, regular_price_frame


def test_momentum_exposure_is_trailing_simple_return():
    df = validate_pit_frame(pit_frame([
        (pd.Timedelta(hours=-23, minutes=-59), 100.0),
        (pd.Timedelta(hours=-1), 110.0),
    ]))
    got = momentum_exposure(df, EVAL_TS, pd.Timedelta(hours=24))
    assert got == pytest.approx(0.10)


def test_momentum_exposure_needs_at_least_two_points():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(hours=-1), 100.0)]))
    assert math.isnan(momentum_exposure(df, EVAL_TS, pd.Timedelta(hours=24)))


def test_carry_exposure_is_trailing_mean_funding():
    rates = [0.0002, -0.0004, -0.0009]
    offsets = [pd.Timedelta(minutes=-3 + i) for i in range(len(rates))]
    df = validate_pit_frame(pit_frame(zip(offsets, rates)))
    got = carry_exposure(df, EVAL_TS, pd.Timedelta(hours=1))
    assert got == pytest.approx(sum(rates) / len(rates))


def test_carry_exposure_no_funding_data_is_nan_not_zero():
    """D1 records no funding channel today (Kraken spot only) -- an empty
    funding frame must read NaN, never a fabricated zero carry."""
    df = validate_pit_frame(pit_frame([]))
    assert math.isnan(carry_exposure(df, EVAL_TS, pd.Timedelta(hours=8)))


def test_size_exposure_matches_hand_computed_negative_log_mean_volume():
    volumes = [80.0, 100.0, 120.0]
    offsets = [pd.Timedelta(minutes=-3 + i) for i in range(len(volumes))]
    df = validate_pit_frame(pit_frame(zip(offsets, volumes)))
    got = size_exposure(df, EVAL_TS, pd.Timedelta(hours=1))
    assert got == pytest.approx(-math.log(100.0))


def test_size_exposure_smaller_volume_gives_larger_raw_value():
    small = validate_pit_frame(pit_frame([(pd.Timedelta(minutes=-1), 10.0)]))
    large = validate_pit_frame(pit_frame([(pd.Timedelta(minutes=-1), 10_000.0)]))
    assert size_exposure(small, EVAL_TS, pd.Timedelta(hours=1)) > \
        size_exposure(large, EVAL_TS, pd.Timedelta(hours=1))


def test_market_beta_matches_hand_computed_ols_beta():
    market = pd.Series([0.01, -0.02, 0.03, 0.00, 0.015])
    asset = 1.5 * market + pd.Series([0.001, -0.001, 0.0005, 0.0, -0.0002])
    got = market_beta(asset, market)
    expected = float(np.cov(asset, market, ddof=1)[0, 1] / np.var(market, ddof=1))
    assert got == pytest.approx(expected)


def test_market_beta_needs_two_shared_observations():
    a = pd.Series([0.01], index=[pd.Timestamp("2026-01-01", tz="UTC")])
    m = pd.Series([0.01], index=[pd.Timestamp("2026-01-01", tz="UTC")])
    assert math.isnan(market_beta(a, m))


def test_market_beta_zero_variance_market_is_nan():
    idx = pd.date_range("2026-01-01", periods=5, freq="D", tz="UTC")
    a = pd.Series([0.01, -0.02, 0.03, 0.0, 0.01], index=idx)
    m = pd.Series([0.0] * 5, index=idx)
    assert math.isnan(market_beta(a, m))


def test_market_composite_returns_averages_across_assets_never_imputing():
    start = EVAL_TS - pd.Timedelta(hours=3)
    freq = pd.Timedelta(hours=1)
    prices = {
        # buckets 21:00/22:00/23:00/00:00 -> returns at 22:00, 23:00, 00:00
        "a": regular_price_frame([100.0, 110.0, 121.0, 133.1], freq=freq, start=start),
        # buckets 21:00/22:00/23:00 only -> returns at 22:00, 23:00; the
        # 00:00 bucket has no observation for "b" at all.
        "b": regular_price_frame([50.0, 55.0, 60.5], freq=freq, start=start),
    }
    got = market_composite_returns(prices, EVAL_TS, pd.Timedelta(hours=4), freq, min_assets=2)
    # 00:00 only has "a" -- below min_assets=2, so it must be dropped
    # rather than averaged as if "b" had returned 0 there.
    assert len(got) == 2
    assert got.iloc[0] == pytest.approx(np.mean([0.1, 0.1]))
    assert got.iloc[1] == pytest.approx(np.mean([0.1, 0.1]))
    last_bucket = EVAL_TS.floor("h")
    assert last_bucket not in got.index


def test_market_composite_returns_requires_minimum_assets():
    prices = {"solo": regular_price_frame([1.0, 2.0], freq=pd.Timedelta(hours=1), start=EVAL_TS)}
    with pytest.raises(InsufficientDataError):
        market_composite_returns(prices, EVAL_TS, pd.Timedelta(hours=1), pd.Timedelta(hours=1))


def _synthetic_universe(rng, n_assets=6, n_steps=40, freq=pd.Timedelta(hours=1)):
    start = EVAL_TS - (n_steps - 1) * freq
    prices, volumes = {}, {}
    for i in range(n_assets):
        rets = rng.normal(0.0005 * (i - n_assets / 2), 0.01, size=n_steps)
        levels = 100.0 * np.cumprod(1.0 + rets)
        prices[f"a{i}"] = regular_price_frame(levels, freq=freq, start=start)
        volumes[f"a{i}"] = regular_price_frame(rng.uniform(100, 500, size=n_steps), freq=freq, start=start)
    return prices, volumes


def test_cross_sectional_exposures_shape_and_columns():
    rng = np.random.default_rng(11)
    prices, volumes = _synthetic_universe(rng)
    table = cross_sectional_exposures(
        prices, EVAL_TS, window=pd.Timedelta(hours=48), return_freq=pd.Timedelta(hours=1),
        volumes=volumes,
    )
    assert list(table.columns) == [MARKET, SIZE, MOMENTUM, CARRY]
    assert set(table.index) == set(prices.keys())
    assert table[CARRY].isna().all()  # no funding frames supplied


def test_cross_sectional_exposures_standardizes_size_momentum_carry():
    rng = np.random.default_rng(12)
    prices, volumes = _synthetic_universe(rng, n_assets=8)
    table = cross_sectional_exposures(
        prices, EVAL_TS, window=pd.Timedelta(hours=48), return_freq=pd.Timedelta(hours=1),
        volumes=volumes,
    )
    for column in (SIZE, MOMENTUM):
        finite = table[column].dropna()
        assert finite.mean() == pytest.approx(0.0, abs=1e-9)
        assert finite.std(ddof=1) == pytest.approx(1.0, rel=1e-9)


def test_cross_sectional_exposures_needs_at_least_two_assets():
    rng = np.random.default_rng(13)
    prices, _ = _synthetic_universe(rng, n_assets=1)
    with pytest.raises(InsufficientDataError):
        cross_sectional_exposures(
            prices, EVAL_TS, window=pd.Timedelta(hours=48), return_freq=pd.Timedelta(hours=1),
        )
