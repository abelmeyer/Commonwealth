"""observatory.engine: planted-regime scenarios + the two-timestamp rule.

Per docs/parallel-tracks.md Track Y: tests on synthetic data with PLANTED
regimes (a constructed vol spike, a constructed funding inversion) that the
engine must label correctly, plus proof that labels are computed strictly
on known_ts data.
"""
from __future__ import annotations

import dataclasses
import math

import pandas as pd
import pytest

from observatory import metrics as M
from observatory.engine import EngineConfig, RegimeEngine
from observatory.timeseries import TwoTimestampViolation

from .helpers import EVAL_TS, hourly_flat, pit_frame

FLAT_PRICE = 100.0
FLAT_VOLUME = 1000.0
FLAT_FUNDING = 0.0001


def _dense_recent_minutes(values, *, start_minutes_back=50, step_minutes=10):
    """(offset, value) pairs every ``step_minutes`` inside the trailing hour."""
    return [
        (pd.Timedelta(minutes=-start_minutes_back + i * step_minutes), v)
        for i, v in enumerate(values)
    ]


def _baseline_price_rows(value=FLAT_PRICE):
    # 23h..1h ago, hourly -- stays inside the 24h growth window (the -24h edge
    # is excluded by trailing_window's half-open boundary).
    return hourly_flat(23, 1, value)


def _quiet_funding_rows():
    return hourly_flat(7, 1, FLAT_FUNDING)


def _quiet_volume_rows():
    return hourly_flat(23, 1, FLAT_VOLUME)


def _engine():
    return RegimeEngine(EngineConfig())


def test_planted_vol_spike_is_labeled_vol_spike():
    volatile = _dense_recent_minutes([110.0, 90.0, 115.0, 85.0, 100.0])
    price = pit_frame(_baseline_price_rows() + volatile)
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    assert reading.label == M.REGIME_VOL_SPIKE
    assert reading.confidence > 0.5
    assert reading.features[M.REALIZED_VOL] > EngineConfig().vol_threshold
    # Interpretability: the winning threshold is present and matches config.
    assert reading.thresholds[M.REALIZED_VOL] == pytest.approx(EngineConfig().vol_threshold)
    assert M.REGIME_VOL_SPIKE in reading.explanation


def test_planted_funding_inversion_is_labeled_funding_inversion():
    price = pit_frame(_baseline_price_rows() + _dense_recent_minutes([FLAT_PRICE] * 5))
    inverted_funding = hourly_flat(7, 1, -0.0015)  # deep, sustained negative funding
    funding = pit_frame(inverted_funding)
    volume = pit_frame(_quiet_volume_rows())

    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    assert reading.label == M.REGIME_FUNDING_INVERSION
    assert reading.confidence > 0.5
    assert reading.features[M.FUNDING_STRESS] < EngineConfig().funding_invert_threshold
    assert M.REGIME_FUNDING_INVERSION in reading.explanation


def test_calm_baseline_scenario_is_labeled_calm():
    price = pit_frame(_baseline_price_rows() + _dense_recent_minutes([FLAT_PRICE] * 5))
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    assert reading.label == M.REGIME_CALM
    assert 0.0 <= reading.confidence <= 1.0


def test_planted_growth_expansion_is_labeled_growth_expansion():
    # Flat for most of the window, then a clean +8% run-up into eval_ts --
    # well clear of the vol-spike/liquidity/funding thresholds.
    price = pit_frame(
        hourly_flat(23, 2, FLAT_PRICE) + [(pd.Timedelta(hours=-1), 108.0), (pd.Timedelta(0), 108.0)]
    )
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    assert reading.label == M.REGIME_GROWTH_EXPANSION
    assert reading.features[M.GROWTH_PROXY] > EngineConfig().growth_expansion_threshold


def test_two_timestamp_rule_future_data_never_moves_the_label():
    volatile = _dense_recent_minutes([110.0, 90.0, 115.0, 85.0, 100.0])
    price = pit_frame(_baseline_price_rows() + volatile)
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    baseline_reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    # Append rows known strictly AFTER eval_ts, deliberately extreme -- if the
    # engine ever leaked future known_ts rows into a label, these would flip it.
    future = pd.Timedelta(minutes=5)
    leaky_price = pd.concat(
        [price, pit_frame([(future, 1.0), (future * 2, 999999.0)])], ignore_index=True
    )
    leaky_funding = pd.concat([funding, pit_frame([(future, -5.0)])], ignore_index=True)
    leaky_volume = pd.concat([volume, pit_frame([(future, 1e9)])], ignore_index=True)

    leaked_reading = _engine().label(
        price=leaky_price, funding=leaky_funding, volume=leaky_volume, eval_ts=EVAL_TS
    )

    assert leaked_reading.label == baseline_reading.label
    assert leaked_reading.confidence == pytest.approx(baseline_reading.confidence)
    assert leaked_reading.features == pytest.approx(baseline_reading.features, nan_ok=True)


def test_engine_rejects_known_before_event_leak():
    known = EVAL_TS - pd.Timedelta(minutes=10)
    event = EVAL_TS  # claims we knew it 10 minutes before it happened
    leaky_price = pd.DataFrame(
        {"known_ts": [known], "event_ts": [event], "value": [100.0]}
    )
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    with pytest.raises(TwoTimestampViolation):
        _engine().label(price=leaky_price, funding=funding, volume=volume, eval_ts=EVAL_TS)


def test_engine_requires_tz_aware_eval_ts():
    price = pit_frame(_baseline_price_rows())
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())
    with pytest.raises(ValueError, match="tz-aware"):
        _engine().label(
            price=price, funding=funding, volume=volume,
            eval_ts=pd.Timestamp("2026-01-02T00:00:00"),
        )


def test_insufficient_history_yields_nan_features_not_a_crash():
    thin_price = pit_frame([(pd.Timedelta(minutes=-1), 100.0)])
    thin_funding = pit_frame([])  # no rows at all
    thin_volume = pit_frame([])

    reading = _engine().label(
        price=thin_price, funding=thin_funding, volume=thin_volume, eval_ts=EVAL_TS
    )

    assert math.isnan(reading.features[M.REALIZED_VOL])
    assert math.isnan(reading.features[M.FUNDING_STRESS])
    assert math.isnan(reading.features[M.LIQUIDITY_PROXY])
    assert math.isnan(reading.features[M.GROWTH_PROXY])
    assert reading.label == M.REGIME_CALM  # a NaN score can never trip a condition


def test_readings_contract_matches_metric_names():
    price = pit_frame(_baseline_price_rows() + _dense_recent_minutes([FLAT_PRICE] * 5))
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)
    readings = reading.readings()

    for metric in (M.REALIZED_VOL, M.FUNDING_STRESS, M.LIQUIDITY_PROXY, M.GROWTH_PROXY,
                   M.REGIME_CONFIDENCE, M.REGIME_ID):
        assert metric in readings
    assert readings[M.REGIME_ID] == float(M.label_to_id(reading.label))
    assert M.id_to_label(int(readings[M.REGIME_ID])) == reading.label


def test_readings_are_a_plain_float_mapping_usable_by_lifecycle_predicates():
    """Cross-package contract check without importing lifecycle (worker isolation):
    mirrors evaluate_predicate's exact shape -- Mapping[str, float] with plain
    < <= > >= == != comparisons -- rather than depending on lifecycle.predicates."""
    price = pit_frame(_baseline_price_rows() + _dense_recent_minutes([FLAT_PRICE] * 5))
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)
    readings = reading.readings()

    assert readings[M.REGIME_ID] <= float(len(M.REGIME_LABELS) - 1)
    assert 0.0 <= readings[M.REGIME_CONFIDENCE] <= 1.0
    for value in readings.values():
        assert isinstance(value, float)


def test_config_thresholds_are_overridable():
    strict_config = dataclasses.replace(EngineConfig(), vol_threshold=0.001, vol_scale=0.001)
    volatile = _dense_recent_minutes([100.1, 99.9, 100.2, 99.8, 100.0])
    price = pit_frame(_baseline_price_rows() + volatile)
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_quiet_volume_rows())

    loose_reading = RegimeEngine(EngineConfig()).label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS
    )
    strict_reading = RegimeEngine(strict_config).label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS
    )

    assert loose_reading.label == M.REGIME_CALM
    assert strict_reading.label == M.REGIME_VOL_SPIKE
