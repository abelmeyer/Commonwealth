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

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

import numpy as np

from options_lab.arbitrage import ArbitrageError, check_arbitrage
from options_lab.vol_surface import SmileSlice, SurfaceFit, SVIParams, SVISlice, VolSurface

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


# --------------------------------------------------------------------------
# Vol-surface input (Track AR, SPEC §13/§14)
# --------------------------------------------------------------------------


def _flat_slice(vol: float, maturity: float, forward: float = 1.0) -> SmileSlice:
    return SmileSlice(maturity=maturity, vol_fn=lambda k, v=vol: np.full_like(k, v), forward=forward)


def _fitted(*slices) -> SurfaceFit:
    surface = VolSurface(slices=slices)
    return SurfaceFit(surface=surface, slice_fits=(), arbitrage=check_arbitrage(surface))


def _liquidity_safe_volume_rows():
    """Baseline with genuine (nonzero) spread, recent volume at the baseline
    mean -- a real, non-NaN, non-tripping liquidity_proxy reading (z ~= 0).

    ``_quiet_volume_rows()`` (used elsewhere in this file) is a CONSTANT
    baseline, which ``liquidity_proxy`` deliberately reads as NaN rather
    than dividing by a zero std (test_features.py). That NaN already scores
    0.0 like every other insufficient-data NaN, which happens to make it the
    max among the four original conditions' safely-negative scores in a
    calm scenario -- fine for the existing calm-label-only assertions, but
    it would mask the vol-surface exclusion this file is testing below, so
    these tests use a volume fixture with an actual liquidity_proxy value.
    """
    baseline = list(zip(
        [pd.Timedelta(hours=h) for h in (-20, -15, -10, -5, -2)],
        [80.0, 90.0, 100.0, 110.0, 120.0],
    ))
    recent = [(pd.Timedelta(minutes=-30), 100.0)]  # at the baseline mean -> z ~= 0
    return baseline + recent


def _calm_pit_frames():
    price = pit_frame(_baseline_price_rows() + _dense_recent_minutes([FLAT_PRICE] * 5))
    funding = pit_frame(_quiet_funding_rows())
    volume = pit_frame(_liquidity_safe_volume_rows())
    return price, funding, volume


def test_planted_vol_surface_term_backwardation_is_labeled_vol_surface_stress():
    # w still rises with maturity (0.30**2*0.25=0.0225 -> 0.20**2*1.00=0.04),
    # arbitrage-free, but the ATM VOL level itself falls -- the backwardation
    # pattern the vol_regime module docstring describes.
    surface = _fitted(_flat_slice(0.30, 0.25), _flat_slice(0.20, 1.00))
    assert surface.arbitrage.is_arbitrage_free
    price, funding, volume = _calm_pit_frames()

    reading = _engine().label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS, vol_surface=surface
    )

    assert reading.label == M.REGIME_VOL_SURFACE_STRESS
    assert reading.features[M.VOL_SURFACE_TERM_SLOPE] == pytest.approx(0.20 - 0.30)
    assert M.VOL_SURFACE_TERM_SLOPE in reading.explanation


def test_planted_vol_surface_level_spike_is_labeled_vol_surface_stress():
    surface = _fitted(_flat_slice(1.50, 1.0))  # ATM IV of 150%, past the placeholder threshold
    assert surface.arbitrage.is_arbitrage_free
    price, funding, volume = _calm_pit_frames()

    reading = _engine().label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS, vol_surface=surface
    )

    assert reading.label == M.REGIME_VOL_SURFACE_STRESS
    assert reading.features[M.VOL_SURFACE_LEVEL] == pytest.approx(1.50)
    assert M.VOL_SURFACE_LEVEL in reading.explanation


def test_planted_vol_surface_steep_skew_is_labeled_vol_surface_stress():
    # A published-shape "steep downside skew" SVI slice (same params used in
    # tests/options_lab/test_vol_surface.py), well clear of the level and
    # calendar conditions -- only the skew condition should fire.
    steep_skew = SVIParams(a=0.01, b=0.25, rho=-0.75, m=0.12, sigma=0.10)
    surface = _fitted(SVISlice(maturity=1.0, forward=1.0, params=steep_skew))
    assert surface.arbitrage.is_arbitrage_free
    price, funding, volume = _calm_pit_frames()

    reading = _engine().label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS, vol_surface=surface
    )

    assert reading.label == M.REGIME_VOL_SURFACE_STRESS
    assert reading.features[M.VOL_SURFACE_SKEW] < EngineConfig().vol_surface_skew_threshold
    assert M.VOL_SURFACE_SKEW in reading.explanation


def test_arbitrage_flagged_surface_is_refused_not_silently_consumed_by_the_engine():
    """The engine must not catch and downgrade an ArbitrageError into a
    reading -- a flagged surface is refused outright (observatory.vol_regime),
    same as options_lab.vol_surface.fit_svi_surface(require_no_arbitrage=True)."""
    crossing = _fitted(
        SmileSlice(maturity=0.25, vol_fn=lambda k: np.full_like(k, 0.45)),
        SmileSlice(maturity=1.00, vol_fn=lambda k: np.full_like(k, 0.18)),
    )
    assert not crossing.arbitrage.is_arbitrage_free
    price, funding, volume = _calm_pit_frames()

    with pytest.raises(ArbitrageError, match="calendar"):
        _engine().label(
            price=price, funding=funding, volume=volume, eval_ts=EVAL_TS, vol_surface=crossing
        )


def test_omitting_vol_surface_does_not_dampen_calm_confidence():
    """Regression guard for the closest-to-tripping exclusion in engine.label:
    if the three vol-surface conditions' NaN scores (0.0) were ever folded
    back into the calm "how close did we come" computation when no surface
    was supplied, this would come back exactly 0.0 instead of the same
    positive number every existing calm caller has always seen."""
    price, funding, volume = _calm_pit_frames()
    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    assert reading.label == M.REGIME_CALM
    assert reading.confidence > 0.0
    assert math.isnan(reading.features[M.VOL_SURFACE_LEVEL])
    assert math.isnan(reading.features[M.VOL_SURFACE_SKEW])
    assert math.isnan(reading.features[M.VOL_SURFACE_TERM_SLOPE])


def test_a_genuinely_thin_surface_does_dampen_calm_confidence():
    """The counterpart to the test above: once a surface IS supplied, a real
    gap in it (single maturity -> NaN term_slope) is a genuine "we don't
    know" and behaves like every other NaN in this engine -- unlike the
    omitted-surface case, it pulls calm confidence down to exactly 0."""
    thin_surface = _fitted(_flat_slice(0.30, 1.0))  # calm level & skew, no second maturity
    price, funding, volume = _calm_pit_frames()

    without_surface = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)
    with_thin_surface = _engine().label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS, vol_surface=thin_surface
    )

    assert with_thin_surface.label == M.REGIME_CALM
    assert without_surface.confidence > 0.0
    assert with_thin_surface.confidence == 0.0


def test_vol_surface_thresholds_travel_with_every_reading():
    """Interpretability contract (SPEC §13): the three new metrics' thresholds
    are present whether or not a surface was supplied, same as the four
    original features."""
    price, funding, volume = _calm_pit_frames()
    reading = _engine().label(price=price, funding=funding, volume=volume, eval_ts=EVAL_TS)

    assert reading.thresholds[M.VOL_SURFACE_LEVEL] == pytest.approx(EngineConfig().vol_surface_level_threshold)
    assert reading.thresholds[M.VOL_SURFACE_SKEW] == pytest.approx(EngineConfig().vol_surface_skew_threshold)
    assert reading.thresholds[M.VOL_SURFACE_TERM_SLOPE] == pytest.approx(
        EngineConfig().vol_surface_term_slope_threshold
    )
