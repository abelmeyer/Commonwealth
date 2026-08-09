"""Differential test: gamemaker.sharpe_ratio vs empyrical.sharpe_ratio (D-095, Track W).

Sharpe is the only Gamemaker statistic that currently overlaps with empyrical
— see test_scope_gap.py for the others named in the Track W charter (Sortino,
max drawdown, annualized volatility) and why they have no gamemaker
implementation to test yet.

Two conventions are DOCUMENTED, not papered over:

1. **ddof=1, both sides.** ``gamemaker.sharpe_ratio`` divides by the sample
   standard deviation (``ddof=1``, Bessel-corrected). ``empyrical.sharpe_ratio``
   does the same internally (``nanstd(..., ddof=1)``). ``test_ddof_matches_our_convention``
   pins this down against a hand-computed ddof=0 alternative so a future
   silent change on either side fails loudly here rather than corrupting a DSR.

2. **Annualization: we don't, empyrical does by default.** ``gamemaker.sharpe_ratio``
   is deliberately PER-PERIOD (module docstring in gamemaker/deflation.py: "All
   Sharpe ratios here are PER-PERIOD (not annualized)") because it feeds the DSR,
   which needs the per-period statistic and its own ``sqrt(T-1)`` scaling — see
   D-057/RULES §2. empyrical annualizes by ``sqrt(ann_factor)`` unless told not
   to (``annualization=1``). We compare against ``annualization=1`` for formula
   agreement, and separately prove the annualization factor is exactly what we'd
   expect if we chose to annualize (``test_annualization_convention_documented``).

Two further divergences are INTENTIONAL and asserted explicitly rather than
avoided:

3. **NaN handling: we fail closed, empyrical fails open.** ``gamemaker.sharpe_ratio``
   raises on any NaN/inf in the input (``_as_returns_array``). empyrical uses
   ``nanmean``/``nanstd`` and silently drops NaNs, returning a number computed
   over the rest. For a statistic that feeds a pass/fail verdict, silently
   dropping observations is the wrong default — RULES §2 is conjunctive and a
   quietly-shrunk sample should never look like a clean pass.

4. **Zero variance / fewer than 2 observations: we raise, empyrical returns
   inf/nan.** Same fail-closed reasoning — an undefined Sharpe should stop the
   gauntlet, not silently emit ``inf`` or ``nan`` for a downstream comparison
   to mishandle.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from gamemaker.deflation import sharpe_ratio

empyrical = pytest.importorskip(
    "empyrical", reason="empyrical is a dev-only oracle (D-095); pip install -r requirements-differential.txt"
)


# ---------------------------------------------------------------------------
# Synthetic return series, including the nasty edges the charter calls out.
# ---------------------------------------------------------------------------

SERIES = {
    "typical_mixed": [0.01, -0.02, 0.03, 0.0, 0.015, -0.005, 0.02],
    "three_samples": [0.01, -0.02, 0.03],
    "two_samples": [0.01, 0.02],
    "all_negative": [-0.01, -0.02, -0.005, -0.03, -0.001],
    "extreme_but_finite": [5.0, -4.5, 6.2, -3.9, 0.1, -0.05],
    "tiny_magnitudes": [1e-9, -2e-9, 3e-9, -1.5e-9],
    "mean_zero_nonzero_variance": [0.01, -0.01, 0.02, -0.02],
    "long_series": list(np.sin(np.linspace(0, 20, 60)) * 0.01),
}


@pytest.mark.parametrize("name", sorted(SERIES))
def test_agrees_with_empyrical_unannualized(name: str) -> None:
    """Same ddof=1 formula, no annualization on either side -> exact agreement."""
    arr = np.asarray(SERIES[name], dtype=float)

    ours = sharpe_ratio(arr)
    theirs = empyrical.sharpe_ratio(arr, annualization=1)

    assert ours == pytest.approx(theirs, rel=1e-9, abs=1e-12)


def test_ddof_matches_our_convention() -> None:
    """Pin ddof=1 explicitly: a ddof=0 (population std) alternative must NOT match."""
    arr = np.asarray(SERIES["typical_mixed"], dtype=float)

    ours = sharpe_ratio(arr)
    theirs_ddof1 = empyrical.sharpe_ratio(arr, annualization=1)
    ddof0_alternative = arr.mean() / arr.std(ddof=0)

    assert ours == pytest.approx(theirs_ddof1, rel=1e-9)
    assert ours != pytest.approx(ddof0_alternative, rel=1e-6)


def test_annualization_convention_documented() -> None:
    """gamemaker is per-period; multiplying by sqrt(252) reproduces empyrical's
    default 'daily' annualization exactly — proving the only difference is the
    annualization step, not the underlying formula."""
    arr = np.asarray(SERIES["typical_mixed"], dtype=float)

    per_period = sharpe_ratio(arr)
    empyrical_default_daily = empyrical.sharpe_ratio(arr)  # period="daily" default, ann_factor=252

    assert per_period * math.sqrt(252) == pytest.approx(empyrical_default_daily, rel=1e-9)


def test_nan_handling_diverges_by_design() -> None:
    """gamemaker fails closed on NaN; empyrical silently drops it. Documented, not fixed."""
    arr_with_nan = np.array([0.01, np.nan, 0.02, 0.03])

    with pytest.raises(ValueError, match="NaN"):
        sharpe_ratio(arr_with_nan)

    # empyrical computes over the non-NaN observations without raising.
    theirs = empyrical.sharpe_ratio(arr_with_nan, annualization=1)
    assert np.isfinite(theirs)


def test_zero_variance_diverges_by_design() -> None:
    """gamemaker raises on zero variance; empyrical returns inf/nan without raising."""
    arr = np.array([0.01, 0.01, 0.01])

    with pytest.raises(ValueError, match="zero variance"):
        sharpe_ratio(arr)

    theirs = empyrical.sharpe_ratio(arr, annualization=1)
    assert not np.isfinite(theirs)  # inf when mean != 0, per empyrical's own 0/0 vs x/0 semantics


def test_below_minimum_observations_diverges_by_design() -> None:
    """gamemaker requires >= 2 observations; empyrical returns nan for a single one."""
    arr = np.array([0.01])

    with pytest.raises(ValueError, match="at least 2"):
        sharpe_ratio(arr)

    theirs = empyrical.sharpe_ratio(arr, annualization=1)
    assert np.isnan(theirs)
