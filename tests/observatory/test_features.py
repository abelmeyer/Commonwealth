"""observatory.features: each feature against hand-computed synthetic values."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from observatory.features import funding_stress, growth_proxy, liquidity_proxy, realized_vol
from observatory.timeseries import validate_pit_frame

from .helpers import pit_frame

EVAL_TS = pd.Timestamp("2026-01-02T00:00:00", tz="UTC")
M = pd.Timedelta(minutes=1)


def test_realized_vol_matches_hand_computed_stdev():
    prices = [100.0, 110.0, 90.0, 115.0]
    offsets = [pd.Timedelta(minutes=-3 + i) for i in range(len(prices))]
    df = validate_pit_frame(pit_frame(zip(offsets, prices)))
    got = realized_vol(df, EVAL_TS, pd.Timedelta(hours=1))
    log_returns = np.diff(np.log(prices))
    expected = float(np.std(log_returns, ddof=1))
    assert got == pytest.approx(expected)


def test_realized_vol_needs_at_least_three_points():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(minutes=-1), 100.0), (pd.Timedelta(0), 101.0)]))
    assert math.isnan(realized_vol(df, EVAL_TS, pd.Timedelta(hours=1)))


def test_realized_vol_ignores_points_outside_window():
    prices = [100.0, 100.0, 100.0]  # inside the window: flat, zero vol
    offsets = [pd.Timedelta(minutes=-3 + i) for i in range(3)]
    rows = list(zip(offsets, prices))
    rows.append((pd.Timedelta(hours=-2), 99999.0))  # wild but outside the 1h window
    df = validate_pit_frame(pit_frame(rows))
    got = realized_vol(df, EVAL_TS, pd.Timedelta(hours=1))
    assert got == pytest.approx(0.0)


def test_funding_stress_is_trailing_mean():
    rates = [0.0002, -0.0004, -0.0009]
    offsets = [pd.Timedelta(minutes=-3 + i) for i in range(len(rates))]
    df = validate_pit_frame(pit_frame(zip(offsets, rates)))
    got = funding_stress(df, EVAL_TS, pd.Timedelta(hours=1))
    assert got == pytest.approx(sum(rates) / len(rates))


def test_funding_stress_empty_window_is_nan():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(hours=-5), 0.0001)]))
    assert math.isnan(funding_stress(df, EVAL_TS, pd.Timedelta(hours=1)))


def test_liquidity_proxy_zscore_matches_hand_computed():
    # Baseline (24h): [80, 90, 100, 110, 120] -> mean=100, std(ddof=1)=15.811...
    baseline_offsets = [pd.Timedelta(hours=h) for h in (-20, -15, -10, -5, -2)]
    baseline_values = [80.0, 90.0, 100.0, 110.0, 120.0]
    # Recent (1h): a single point well below the baseline.
    recent = [(pd.Timedelta(minutes=-30), 70.0)]
    df = validate_pit_frame(pit_frame(list(zip(baseline_offsets, baseline_values)) + recent))
    got = liquidity_proxy(
        df, EVAL_TS, short_window=pd.Timedelta(hours=1), baseline_window=pd.Timedelta(hours=24)
    )
    baseline_mean = float(np.mean(baseline_values + [70.0]))
    baseline_std = float(np.std(baseline_values + [70.0], ddof=1))
    expected = (70.0 - baseline_mean) / baseline_std
    assert got == pytest.approx(expected)
    assert got < 0  # recent volume sits below its own baseline


def test_liquidity_proxy_rejects_short_window_longer_than_baseline():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(hours=-1), 100.0)]))
    with pytest.raises(ValueError, match="short_window"):
        liquidity_proxy(
            df, EVAL_TS, short_window=pd.Timedelta(hours=48), baseline_window=pd.Timedelta(hours=24)
        )


def test_liquidity_proxy_constant_baseline_is_nan_not_zero_division():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(hours=h), 100.0) for h in range(-10, 0)]))
    got = liquidity_proxy(
        df, EVAL_TS, short_window=pd.Timedelta(hours=1), baseline_window=pd.Timedelta(hours=24)
    )
    assert math.isnan(got)


def test_growth_proxy_is_trailing_simple_return():
    df = validate_pit_frame(
        pit_frame([(pd.Timedelta(hours=-23, minutes=-59), 100.0), (pd.Timedelta(hours=-1), 110.0)])
    )
    got = growth_proxy(df, EVAL_TS, pd.Timedelta(hours=24))
    assert got == pytest.approx(0.10)


def test_growth_proxy_needs_at_least_two_points():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(hours=-1), 100.0)]))
    assert math.isnan(growth_proxy(df, EVAL_TS, pd.Timedelta(hours=24)))
