"""funnel.attribution: SPEC §11 factor attribution, wired to the factors package.

Three things this file has to show, matching the module's own claims:

1. Given a synthetic D1-sized universe (enough assets to identify the
   4-factor slate), :func:`attribute_tribute_returns` produces a real
   :class:`factors.attribution.AttributionResult` whose bookkeeping identity
   holds — the same identity ``tests/factors/test_attribution.py`` already
   pins for the underlying math, checked here through the funnel's own
   wiring rather than restated.
2. :func:`district1_exposure_inputs` correctly reshapes a recorder-schema
   frame (many assets, one channel) into the per-asset PIT frames
   ``factors.exposures`` expects, inventing nothing for an asset or channel
   that was not there.
3. :func:`run_after_verdict` NEVER raises — an undersized universe (D1
   today: 3 assets against 4 factors) comes back as an honest ``ran=False``
   with the reason named, not a crash and not a silent empty report.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from cornucopia.recorder import schemas as S
from factors.errors import InsufficientDataError
from factors.timeseries import bucketed_returns

from funnel.attribution import (
    AttributionOutcome,
    attribute_tribute_returns,
    district1_exposure_inputs,
    run_after_verdict,
)

START = pd.Timestamp("2026-01-01T00:00:00Z")
WINDOW = pd.Timedelta(hours=10)
FREQ = pd.Timedelta(hours=1)
N_HOURS = 60


def _pit_frame(seed: int, base: float, drift: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range(START, periods=N_HOURS, freq="h", tz="UTC")
    values = base * np.cumprod(1.0 + drift + rng.normal(0.0, 0.01, size=N_HOURS))
    return pd.DataFrame({"known_ts": ts, "event_ts": ts, "value": values})


def _synthetic_universe(n_assets: int = 6):
    """(prices, volumes, funding) for ``n_assets`` synthetic D1-style assets.

    All three are supplied with real cross-sectional variation. Leaving any
    one of them out (as D1 does for funding today — no Kraken Derivatives US
    connector, per ``factors.exposures``'s module docstring) makes that whole
    factor column NaN for every asset, and
    ``factors.model.estimate_period_factor_returns`` drops a row that has ANY
    NaN entry — so an entirely-NaN factor column makes every period
    unsolvable, not just that one factor unexplained. That is a real,
    structural fact about the current model (flagged in this track's
    decision-inbox entry), not a bug in this test fixture, and it is exactly
    why D1 attribution is expected to report ``ran=False`` on live data until
    funding is recorded.
    """
    prices = {
        f"ASSET{i}": _pit_frame(seed=i, base=100.0, drift=0.0006 * (i - n_assets / 2))
        for i in range(n_assets)
    }
    volumes = {
        f"ASSET{i}": _pit_frame(seed=100 + i, base=1_000.0 * (i + 1), drift=0.0)
        for i in range(n_assets)
    }
    funding = {
        f"ASSET{i}": _pit_frame(seed=200 + i, base=0.0001 * (i + 1), drift=0.0)
        for i in range(n_assets)
    }
    return prices, volumes, funding


def _target_returns(prices, asset: str, *, n_periods: int = 30) -> pd.Series:
    """One asset's own bucketed return series — a stand-in for a tribute's
    Arena return series, built the same way :func:`_period_asset_returns`
    (inside ``funnel.attribution``) reads any asset's periodic return."""
    eval_points = pd.date_range(START + WINDOW, periods=n_periods, freq="h", tz="UTC")
    values = {}
    for ts in eval_points:
        series = bucketed_returns(prices[asset], ts, window=2 * FREQ, freq=FREQ)
        if len(series):
            values[ts] = float(series.iloc[-1])
    return pd.Series(values)


# ---------------------------------------------------------------------------
# 1. attribute_tribute_returns: the bookkeeping identity holds
# ---------------------------------------------------------------------------


def test_attribute_tribute_returns_reconciles_the_bookkeeping_identity():
    prices, volumes, funding = _synthetic_universe()
    target = _target_returns(prices, "ASSET0")

    result = attribute_tribute_returns(
        target, prices, window=WINDOW, return_freq=FREQ, volumes=volumes, funding=funding
    )

    reconstructed = (
        result.alpha * result.n_periods
        + result.factor_contribution.sum()
        + result.residual_contribution
    )
    assert reconstructed == pytest.approx(result.total_return, abs=1e-6)
    assert result.n_periods >= 6  # K=4 factors + intercept + >=1 residual dof


def test_attribute_tribute_returns_needs_a_datetime_index():
    prices, volumes, funding = _synthetic_universe()
    target = pd.Series([0.01, 0.02, 0.03, 0.04, 0.05, 0.06])  # no DatetimeIndex

    with pytest.raises(TypeError, match="DatetimeIndex"):
        attribute_tribute_returns(
            target, prices, window=WINDOW, return_freq=FREQ, volumes=volumes, funding=funding
        )


def test_a_universe_too_small_to_identify_the_slate_is_refused_not_crashed():
    """D1 today: 3 recorded assets, 4 factors. factors.model's own limit."""
    prices, volumes, funding = _synthetic_universe(n_assets=3)
    target = _target_returns(prices, "ASSET0")

    with pytest.raises(InsufficientDataError):
        attribute_tribute_returns(
            target, prices, window=WINDOW, return_freq=FREQ, volumes=volumes, funding=funding
        )


# ---------------------------------------------------------------------------
# 2. district1_exposure_inputs: reshaping, not inventing
# ---------------------------------------------------------------------------


def test_district1_exposure_inputs_splits_the_recorded_trades_frame_by_symbol():
    ts = pd.date_range(START, periods=5, freq="h", tz="UTC")
    btc_prices = np.linspace(100.0, 110.0, 5)
    eth_prices = np.linspace(10.0, 11.0, 5)
    trades = pd.DataFrame(
        {
            S.SYMBOL: ["BTC"] * 5 + ["ETH"] * 5,
            S.KNOWN_TS: list(ts) * 2,
            S.EVENT_TS: list(ts) * 2,
            S.PRICE: list(btc_prices) + list(eth_prices),
            S.SIZE: [1.0] * 10,
        }
    )

    prices, volumes, funding = district1_exposure_inputs({S.CHANNEL_TRADES: trades})

    assert set(prices) == {"BTC", "ETH"}
    assert set(volumes) == {"BTC", "ETH"}
    assert funding == {}  # no funding channel on D1 today — absent, not invented
    assert np.allclose(prices["BTC"]["value"].to_numpy(), btc_prices)
    assert np.allclose(prices["ETH"]["value"].to_numpy(), eth_prices)


def test_district1_exposure_inputs_is_empty_for_no_frames():
    prices, volumes, funding = district1_exposure_inputs({})
    assert prices == {} and volumes == {} and funding == {}


# ---------------------------------------------------------------------------
# 3. run_after_verdict: never raises
# ---------------------------------------------------------------------------


def test_run_after_verdict_never_raises_and_names_why_on_failure():
    outcome = run_after_verdict("T-TEST", pd.Series([0.01], index=[START]), frames={})

    assert isinstance(outcome, AttributionOutcome)
    assert outcome.ran is False
    assert "InsufficientDataError" in outcome.error
    assert outcome.to_dict() == {
        "tribute_id": "T-TEST",
        "ran": False,
        "error": outcome.error,
    }


def test_run_after_verdict_reports_a_real_attribution_when_the_data_supports_it():
    prices, volumes, funding = _synthetic_universe()
    target = _target_returns(prices, "ASSET0")

    def _trades_frame(symbol):
        p = prices[symbol]
        return pd.DataFrame(
            {
                S.SYMBOL: symbol,
                S.KNOWN_TS: p["known_ts"],
                S.EVENT_TS: p["event_ts"],
                S.PRICE: p["value"],
                S.SIZE: volumes[symbol]["value"].to_numpy(),
            }
        )

    def _funding_frame(symbol):
        f = funding[symbol]
        return pd.DataFrame(
            {
                S.SYMBOL: symbol,
                S.KNOWN_TS: f["known_ts"],
                S.EVENT_TS: f["event_ts"],
                S.FUNDING_RATE: f["value"],
            }
        )

    trades = pd.concat([_trades_frame(asset) for asset in prices], ignore_index=True)
    funding_frame = pd.concat([_funding_frame(asset) for asset in prices], ignore_index=True)
    frames = {S.CHANNEL_TRADES: trades, S.CHANNEL_FUNDING: funding_frame}

    outcome = run_after_verdict("T-TEST", target, frames, window=WINDOW, return_freq=FREQ)

    assert outcome.ran is True, outcome.error
    payload = outcome.to_dict()
    assert payload["ran"] is True and payload["error"] is None
    assert payload["n_periods"] >= 6
    assert set(payload["loadings"]) == {"market", "size", "momentum", "carry"}
    assert isinstance(payload["is_repackaged_beta"], bool)


def test_run_after_verdict_catches_an_unexpected_frame_shape_too():
    """Not just factors.errors.* — any exception is the same fact to this
    caller (D-010: it never touches the verdict, whatever broke)."""
    broken_frames = {S.CHANNEL_TRADES: "not a dataframe"}

    outcome = run_after_verdict("T-TEST", pd.Series([0.01], index=[START]), broken_frames)

    assert outcome.ran is False
    assert outcome.error
