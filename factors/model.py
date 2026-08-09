"""The cross-sectional factor model proper (SPEC §11, Track BA).

Barra-style: at each period, given the assets' known exposures (style
characteristics from :mod:`factors.exposures`, as of the period's start) and
their realized returns (over that period), solve a cross-sectional
least-squares regression for the period's **factor returns** — the return
each unit of exposure to market/size/momentum/carry earned that period —
and the **residuals**, the per-asset return the factors do not explain
(idiosyncratic return, feeding :func:`factors.covariance.idiosyncratic_variance`).

This needs strictly more assets than factors in any period it is asked to
solve (an ``N x K`` system with ``N <= K`` has no unique least-squares
solution) and raises rather than returning an underdetermined answer. D1
today (BTC/ETH/SOL, 3 assets) is smaller than the 4-factor slate this
package implements — this function will correctly refuse to run against the
live D1 universe until it grows past 4 assets, or a period is fit against a
subset of factors. That is an honest data-availability limit, not a code
bug, and it is exactly why every test in ``tests/factors/`` uses a
synthetic universe wide enough to identify the system.
"""
from __future__ import annotations

from typing import Mapping, Tuple

import numpy as np
import pandas as pd

from .errors import InsufficientDataError


def estimate_period_factor_returns(
    exposures: pd.DataFrame, returns: pd.Series,
) -> "Tuple[pd.Series, pd.Series]":
    """One period's cross-sectional regression: ``returns = exposures @ f + e``.

    ``exposures`` is ``(N assets, K factors)``, ``returns`` is ``(N assets,)``
    for the same period. Aligns on the intersection of both indices (an
    asset missing from either is simply excluded from that period, never
    imputed) and requires at least ``K + 1`` assets after alignment.

    Returns ``(factor_returns, residuals)``: a ``K``-length ``Series``
    indexed by factor name, and an ``N``-length ``Series`` indexed by the
    assets actually used.
    """
    common_assets = exposures.index.intersection(returns.index)
    k = exposures.shape[1]
    if len(common_assets) < k + 1:
        raise InsufficientDataError(
            f"cross-sectional regression needs at least {k + 1} assets "
            f"(K={k} factors + 1), got {len(common_assets)} with both exposures and returns"
        )
    x = exposures.loc[common_assets].to_numpy(dtype=float)
    y = returns.loc[common_assets].to_numpy(dtype=float)
    if np.any(np.isnan(x)) or np.any(np.isnan(y)):
        finite_rows = ~(np.isnan(x).any(axis=1) | np.isnan(y))
        common_assets = common_assets[finite_rows]
        x = x[finite_rows]
        y = y[finite_rows]
        if len(common_assets) < k + 1:
            raise InsufficientDataError(
                f"cross-sectional regression needs at least {k + 1} assets with finite "
                f"exposures and returns, got {len(common_assets)} after dropping NaN rows"
            )
    coefficients, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
    fitted = x @ coefficients
    factor_returns = pd.Series(coefficients, index=exposures.columns)
    residuals = pd.Series(y - fitted, index=common_assets)
    return factor_returns, residuals


def estimate_factor_return_panel(
    exposures_by_period: Mapping[pd.Timestamp, pd.DataFrame],
    returns_by_period: Mapping[pd.Timestamp, pd.Series],
) -> "Tuple[pd.DataFrame, pd.DataFrame]":
    """Run :func:`estimate_period_factor_returns` across every shared period.

    Periods are the intersection of both mappings' keys, sorted ascending.
    Returns ``(factor_returns, residuals)``: a ``(T periods, K factors)``
    ``DataFrame`` and a ``(T periods, N assets)`` ``DataFrame`` (union of
    assets across periods; an asset absent from a given period's regression
    is NaN there, not zero).

    Raises on the first period that cannot be solved (too few assets after
    alignment), naming the period — a panel that silently skipped bad
    periods would make gaps in the factor-return history invisible
    downstream, exactly the kind of silent failure CLAUDE.md's fail-closed
    posture exists to prevent.
    """
    common_periods = sorted(set(exposures_by_period) & set(returns_by_period))
    if not common_periods:
        raise InsufficientDataError(
            "estimate_factor_return_panel found no periods common to both "
            "exposures_by_period and returns_by_period"
        )
    factor_rows = {}
    residual_rows = {}
    for period in common_periods:
        try:
            factor_returns, residuals = estimate_period_factor_returns(
                exposures_by_period[period], returns_by_period[period],
            )
        except InsufficientDataError as exc:
            raise InsufficientDataError(f"period {period!r}: {exc}") from exc
        factor_rows[period] = factor_returns
        residual_rows[period] = residuals

    factor_panel = pd.DataFrame.from_dict(factor_rows, orient="index")
    residual_panel = pd.DataFrame.from_dict(residual_rows, orient="index")
    return factor_panel.sort_index(), residual_panel.sort_index()
