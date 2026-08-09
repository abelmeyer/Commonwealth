"""Feature computation over PIT series (SPEC §13, Track Y).

Every function here takes a validated PIT frame (``observatory.timeseries
.validate_pit_frame``) and an ``eval_ts``, and returns a single float
computed strictly from rows with ``known_ts <= eval_ts`` — the
two-timestamp rule. NaN means "not enough history yet to compute this",
never "zero"; the engine (``observatory.engine``) treats NaN as a neutral,
non-tripping reading rather than silently scoring it as calm.

Two of these four features stand in for data this project does not have
yet. SPEC §13 asks for growth/inflation/liquidity *macro* proxies; there is
no macro data source wired into Cornucopia today, so ``growth_proxy`` and
``liquidity_proxy`` below are crypto-native placeholders (price momentum,
volume vs. its own baseline) documented as such per function. This mirrors
how Kronos (D-028) is a later, gated input rather than something silently
assumed: swapping in real macro proxies is future work, not a hidden
assumption baked into these names.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .timeseries import VALUE, trailing_window


def realized_vol(price: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta,
                  *, annualization_factor: float = 1.0) -> float:
    """Stdev of log returns of ``price`` over the trailing window.

    ``annualization_factor`` is a caller-supplied multiplier (e.g.
    ``sqrt(periods_per_year)`` for a known, regular sampling cadence); the
    default of 1.0 leaves the raw per-sample stdev, which is all the
    synthetic tests need and avoids this package guessing a sampling
    frequency it cannot verify from the data alone.
    """
    window_df = trailing_window(price, eval_ts, window)
    values = window_df[VALUE].to_numpy(dtype="float64")
    if len(values) < 3 or np.any(values <= 0):
        return float("nan")
    log_returns = np.diff(np.log(values))
    if len(log_returns) < 2:
        return float("nan")
    return float(np.std(log_returns, ddof=1) * annualization_factor)


def funding_stress(funding: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> float:
    """Mean funding rate over the trailing window.

    Sustained negative funding (shorts paying longs) is a funding
    inversion — a crypto-specific stress condition (SPEC §13).
    """
    window_df = trailing_window(funding, eval_ts, window)
    if window_df.empty:
        return float("nan")
    return float(window_df[VALUE].mean())


def liquidity_proxy(volume: pd.DataFrame, eval_ts: pd.Timestamp, *,
                     short_window: pd.Timedelta, baseline_window: pd.Timedelta) -> float:
    """Z-score of recent trading volume against its own longer baseline.

    A crypto-native liquidity stand-in (see module docstring): recent
    turnover well below its own baseline is a drain. ``short_window`` must
    be <= ``baseline_window``; the baseline includes the short window (it
    is not excluded), matching how a participant would naturally judge
    "recent vs. typical" rather than treating them as disjoint periods.
    """
    if short_window > baseline_window:
        raise ValueError("short_window must be <= baseline_window")
    baseline_df = trailing_window(volume, eval_ts, baseline_window)
    if baseline_df.empty:
        return float("nan")
    recent_df = trailing_window(volume, eval_ts, short_window)
    if recent_df.empty:
        return float("nan")
    baseline_mean = float(baseline_df[VALUE].mean())
    baseline_std = float(baseline_df[VALUE].std(ddof=1)) if len(baseline_df) > 1 else 0.0
    recent_mean = float(recent_df[VALUE].mean())
    if baseline_std == 0.0:
        return float("nan")
    return (recent_mean - baseline_mean) / baseline_std


def growth_proxy(price: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> float:
    """Trailing simple return of ``price`` over the window.

    A crypto-native growth stand-in (price momentum) — see the module
    docstring for why this is not macro growth data.
    """
    window_df = trailing_window(price, eval_ts, window)
    if len(window_df) < 2:
        return float("nan")
    first = float(window_df[VALUE].iloc[0])
    last = float(window_df[VALUE].iloc[-1])
    if first == 0.0 or math.isnan(first) or math.isnan(last):
        return float("nan")
    return last / first - 1.0
