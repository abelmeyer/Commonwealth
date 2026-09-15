"""Factor attribution for a judged tribute (SPEC §11, D-010).

**D-010 is absolute: attribution is a REPORT, never a verdict input.** Every
public entry point in this module is called strictly after
``gamemaker.gauntlet.run_gauntlet`` has already produced a ``Verdict`` and
the funnel has already decided a disposition from it. Nothing here can
change either: :func:`run_after_verdict` takes no argument that could feed
back into ``funnel.disposition.decide``, and it never raises — any failure,
from a three-asset universe too small to identify a four-factor model to a
malformed price frame, is caught and reported on the returned
:class:`AttributionOutcome` rather than propagated. ``funnel.runner`` calls
this after the verdict is filed and appends the outcome as one more artifact
next to it; a failure here cannot touch the gauntlet's own stage result,
the disposition, or the funnel's exit code (see
``tests/funnel/test_attribution_never_touches_verdict.py``).

**It never recomputes the tribute's own returns.** ``target_returns`` is the
same per-period series the gauntlet already scored — the selected sweep
column, on the sweep's own event-clock index
(``funnel.sweeps.SweepOutcome.returns_index``) — handed straight to
``factors.attribution.attribute_returns``. The one thing this module DOES
compute is the factor-return panel to regress against, because nothing in
the funnel had ever called ``factors.model``/``factors.exposures`` before
(Track BA's package existed, untouched: ``grep -rn "from factors" funnel/``
was empty). That panel is built from the same recorded price/volume/funding
frames the sweep already read (``TributeFunnel.sweep_runner.frames``),
reshaped into the per-asset point-in-time frames ``factors.exposures``
expects — no new data source, no second read of the tape.

**Periodization is this module's own choice, not ``factors``'.** The factor
model needs one realized per-asset return per evaluation period; this module
takes that period's *most recent* ``return_freq``-wide bucket ending at the
evaluation timestamp (:func:`_period_asset_returns`), which is the same
"trailing window, last completed bucket" convention
``factors.exposures.momentum_exposure`` already uses for its own
characteristic. Flagged for integrator review per ``docs/parallel-tracks.md``
("ambiguous architectural choice -> most conservative option, flag in the PR
body"): a different periodization (e.g. non-overlapping calendar buckets)
would produce different factor returns, and nothing in ``factors/`` itself
prescribes one.

**Honest on District 1 today.** D1 has three recorded assets (BTC/ETH/SOL)
against this package's four-factor slate, and ``factors.model`` correctly
refuses to identify a 4-factor system from 3 assets
(``factors/model.py``'s own docstring). So on live D1 data every call here
is expected to come back ``ran=False`` with that exact reason attached —
"could not compute" — which is a different, and differently worded,
condition from "no tribute has been judged yet" (the Capitol's
honest-empty case, ``capitol/export/snapshots.py``) and from a caller that
never invoked this module at all. All three read differently on the
artifact; none of them silently return a zero.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S
from factors.attribution import AttributionResult, attribute_returns
from factors.errors import InsufficientDataError
from factors.exposures import cross_sectional_exposures
from factors.model import estimate_factor_return_panel
from factors.timeseries import bucketed_returns

log = logging.getLogger("funnel.attribution")

#: Trailing lookback for each period's cross-sectional exposures, and the
#: bucket width periods and realized returns are sampled at. Matched to
#: SPEC §7's shortest common D1 horizon (hours, not the funnel's own choice
#: of tribute) rather than to any one tribute's declared horizon, because a
#: single factor-return panel is meant to serve every tribute this run
#: attributes, not be refit per manifest.
DEFAULT_WINDOW = pd.Timedelta(days=30)
DEFAULT_RETURN_FREQ = pd.Timedelta(hours=1)


# ---------------------------------------------------------------------------
# Recorded frames -> the per-asset PIT frames factors.exposures expects
# ---------------------------------------------------------------------------


def _per_asset_pit_frames(frame: Optional[pd.DataFrame], *, value_col: str) -> Dict[str, pd.DataFrame]:
    """One recorder-schema frame (many assets, one channel) -> {asset: PIT frame}.

    ``factors.timeseries.validate_pit_frame`` wants exactly
    ``known_ts``/``event_ts``/``value``; the recorder's frames carry those
    same two timestamps under the same names (``cornucopia.recorder.schemas``)
    plus a ``symbol`` column this function splits on. No value is invented
    and no row is dropped — an asset absent from ``frame`` simply has no key
    in the returned mapping, which is what ``cross_sectional_exposures``
    already treats as "no exposure for this factor on this asset".
    """
    if frame is None or frame.empty:
        return {}
    out: Dict[str, pd.DataFrame] = {}
    for symbol, group in frame.groupby(S.SYMBOL):
        out[str(symbol)] = pd.DataFrame(
            {
                "known_ts": group[S.KNOWN_TS].to_numpy(),
                "event_ts": group[S.EVENT_TS].to_numpy(),
                "value": group[value_col].to_numpy(dtype=float),
            }
        )
    return out


def district1_exposure_inputs(
    frames: Mapping[str, pd.DataFrame],
) -> Tuple[Dict[str, pd.DataFrame], Dict[str, pd.DataFrame], Dict[str, pd.DataFrame]]:
    """``(prices, volumes, funding)`` — the three ``cross_sectional_exposures`` inputs.

    Built from whatever the sweep already read (``TributeFunnel.sweep_runner
    .frames``): the trades channel supplies both price (market/momentum) and
    traded size (the size proxy — see ``factors.exposures`` module docstring
    on why traded notional stands in for market cap); the funding channel
    supplies carry, empty on D1 today exactly as ``factors.exposures.
    carry_exposure`` documents.
    """
    trades = frames.get(S.CHANNEL_TRADES)
    prices = _per_asset_pit_frames(trades, value_col=S.PRICE)
    volumes = _per_asset_pit_frames(trades, value_col=S.SIZE)
    funding = _per_asset_pit_frames(frames.get(S.CHANNEL_FUNDING), value_col=S.FUNDING_RATE)
    return prices, volumes, funding


# ---------------------------------------------------------------------------
# The factor-return panel this module builds (see module docstring)
# ---------------------------------------------------------------------------


def _period_asset_returns(
    prices: Mapping[str, pd.DataFrame], eval_ts: pd.Timestamp, return_freq: pd.Timedelta
) -> pd.Series:
    """Each asset's realized return in the most recent completed bucket ending at ``eval_ts``.

    Two buckets of trailing window is the minimum ``bucketed_returns`` needs
    to report a change at all (one bucket has nothing to difference against);
    the last entry is that bucket's return. An asset with no observation in
    either bucket is simply absent — never zero (see module docstring).
    """
    values: Dict[str, float] = {}
    for asset, frame in prices.items():
        series = bucketed_returns(frame, eval_ts, window=2 * return_freq, freq=return_freq)
        if len(series):
            values[asset] = float(series.iloc[-1])
    return pd.Series(values, dtype=float)


def factor_return_panel(
    prices: Mapping[str, pd.DataFrame],
    periods: pd.DatetimeIndex,
    *,
    window: pd.Timedelta,
    return_freq: pd.Timedelta,
    volumes: Optional[Mapping[str, pd.DataFrame]] = None,
    funding: Optional[Mapping[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    """The ``(T periods, K factors)`` factor-return panel to attribute against.

    One row per period in ``periods`` that has both computable exposures and
    at least one asset with a realized return; ``factors.model.
    estimate_factor_return_panel`` does the actual cross-sectional solve
    (and is exactly what raises ``InsufficientDataError`` naming the period
    the universe is too small to identify — see module docstring on D1
    today).
    """
    if len(prices) < 2:
        raise InsufficientDataError(
            f"factor_return_panel needs at least 2 assets with recorded prices, got {len(prices)}"
        )
    exposures_by_period: Dict[pd.Timestamp, pd.DataFrame] = {}
    returns_by_period: Dict[pd.Timestamp, pd.Series] = {}
    for ts in periods:
        realized = _period_asset_returns(prices, ts, return_freq)
        if realized.empty:
            continue
        exposures_by_period[ts] = cross_sectional_exposures(
            prices, ts, window=window, return_freq=return_freq, volumes=volumes, funding=funding,
        )
        returns_by_period[ts] = realized
    if not exposures_by_period:
        raise InsufficientDataError(
            f"none of the {len(periods)} candidate period(s) had a realized asset "
            "return to regress — no factor-return panel can be built"
        )
    factor_returns, _residuals = estimate_factor_return_panel(exposures_by_period, returns_by_period)
    return factor_returns


def attribute_tribute_returns(
    target_returns: pd.Series,
    prices: Mapping[str, pd.DataFrame],
    *,
    window: pd.Timedelta = DEFAULT_WINDOW,
    return_freq: pd.Timedelta = DEFAULT_RETURN_FREQ,
    volumes: Optional[Mapping[str, pd.DataFrame]] = None,
    funding: Optional[Mapping[str, pd.DataFrame]] = None,
) -> AttributionResult:
    """Factor-attribute an ALREADY-COMPUTED return series. Raises; never swallows.

    ``target_returns`` is reused verbatim — see module docstring — and must
    carry a tz-aware ``DatetimeIndex`` (the sweep's own event-clock index).
    The evaluation periods are that index's own timestamps, floored to
    ``return_freq`` and deduplicated, so the factor panel is only ever built
    where the tribute itself has a return to attribute.
    """
    if not isinstance(target_returns.index, pd.DatetimeIndex):
        raise TypeError(
            "target_returns must be indexed by a tz-aware DatetimeIndex (the sweep's "
            f"own event clock), got {type(target_returns.index).__name__}"
        )
    periods = pd.DatetimeIndex(sorted(set(target_returns.index.floor(return_freq))))
    panel = factor_return_panel(
        prices, periods, window=window, return_freq=return_freq, volumes=volumes, funding=funding,
    )
    return attribute_returns(target_returns, panel)


# ---------------------------------------------------------------------------
# The report: never raises, never touches the verdict
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttributionOutcome:
    """What ``run_after_verdict`` produced, or the honest reason it did not.

    ``ran=False`` is not an error the caller must handle — it is the
    expected shape of this report on D1 today (see module docstring), and
    ``error`` names the specific reason so "could not compute" is never
    confused with "did not run" or "not yet judged".
    """

    tribute_id: str
    ran: bool
    result: Optional[AttributionResult] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        if not self.ran:
            return {"tribute_id": self.tribute_id, "ran": False, "error": self.error}
        r = self.result
        assert r is not None  # ran=True is only ever constructed with a result
        return {
            "tribute_id": self.tribute_id,
            "ran": True,
            "error": None,
            "alpha": r.alpha,
            "loadings": {k: (None if math.isnan(v) else v) for k, v in r.loadings.items()},
            "r_squared": None if math.isnan(r.r_squared) else r.r_squared,
            "factor_contribution": {
                k: (None if math.isnan(v) else v) for k, v in r.factor_contribution.items()
            },
            "residual_contribution": r.residual_contribution,
            "total_return": r.total_return,
            "n_periods": r.n_periods,
            "is_repackaged_beta": r.is_repackaged_beta,
        }


def run_after_verdict(
    tribute_id: str,
    target_returns: pd.Series,
    frames: Mapping[str, pd.DataFrame],
    *,
    window: pd.Timedelta = DEFAULT_WINDOW,
    return_freq: pd.Timedelta = DEFAULT_RETURN_FREQ,
) -> AttributionOutcome:
    """The one call ``funnel.runner`` makes, strictly after the verdict is filed.

    Deliberately catches every exception, not a curated subset: D-010 says a
    failure here is logged and can never change the verdict, and a
    ``FactorsError`` versus an unrelated ``KeyError`` in a malformed frame
    are the same fact from the caller's point of view — attribution did not
    run, and the gauntlet's own result is untouched either way.
    """
    try:
        prices, volumes, funding = district1_exposure_inputs(frames)
        result = attribute_tribute_returns(
            target_returns, prices, window=window, return_freq=return_freq,
            volumes=volumes, funding=funding,
        )
        return AttributionOutcome(tribute_id=tribute_id, ran=True, result=result)
    except Exception as exc:  # noqa: BLE001 - D-010: nothing here may reach the caller
        log.warning(
            "factor attribution for %s did not run: %s: %s", tribute_id, type(exc).__name__, exc
        )
        return AttributionOutcome(
            tribute_id=tribute_id, ran=False, error=f"{type(exc).__name__}: {exc}"
        )


__all__ = [
    "DEFAULT_RETURN_FREQ",
    "DEFAULT_WINDOW",
    "AttributionOutcome",
    "attribute_tribute_returns",
    "district1_exposure_inputs",
    "factor_return_panel",
    "run_after_verdict",
]
