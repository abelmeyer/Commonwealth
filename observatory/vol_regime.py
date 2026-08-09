"""Vol-surface-derived regime feature (SPEC §13, §14, Track AR).

Turns a fitted ``options_lab`` volatility surface into three interpretable
numbers -- level, skew, term slope -- on the same footing as
``observatory.features``: named, comparable to a documented threshold, NaN
when there is not enough surface to compute them. This is the
options-market counterpart to the ``vol_spike`` condition (which reads
realized returns): implied vol is a forward-looking, priced-in view that can
diverge from what has actually realized, ahead of a repricing.

A surface the fitter itself flagged as arbitrageable is not a market view --
it is the fitter's own artefact (SPEC §14, ``options_lab.arbitrage``) -- so
``vol_regime_features`` refuses one outright (re-raises
``options_lab.arbitrage.ArbitrageError``) rather than extracting numbers
from it with a caveat. Nothing here repairs or launders a flagged surface.

Kronos (D-028) is a separate, still-gated candidate input to the regime
engine; this module does not touch it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from options_lab.arbitrage import ArbitrageError, total_variance_derivatives
from options_lab.vol_surface import SurfaceFit

_K_ATM = np.array([0.0])


@dataclass(frozen=True)
class VolRegimeFeatures:
    """Level/skew/term-slope read off one fitted, arbitrage-checked surface.

    ``level``: at-the-money implied vol of the front (shortest-maturity)
    slice.

    ``skew``: d(implied vol)/d(log-forward-moneyness) at the money on the
    front slice. Negative is the usual sign (puts bid relative to calls);
    more negative means a steeper skew.

    ``term_slope``: back-slice ATM vol minus front-slice ATM vol. Negative
    is backwardation -- near-dated risk priced above far-dated -- which is a
    legitimate, arbitrage-free pattern (total variance can still rise with
    maturity while the vol *level* falls, since total variance is vol
    squared times time). NaN when the surface has only one maturity, same
    convention as ``observatory.features``: not enough term structure to
    compute this, not a claim that the slope is zero.
    """

    level: float
    skew: float
    term_slope: float
    front_maturity: float
    back_maturity: float | None


def vol_regime_features(fit: SurfaceFit) -> VolRegimeFeatures:
    """Extract level/skew/term-slope from a fitted surface.

    Raises ``options_lab.arbitrage.ArbitrageError`` if ``fit.arbitrage`` is
    not clean -- see the module docstring. Callers must not catch this and
    fall back to a partial reading; a flagged surface is refused, not
    downgraded.
    """
    if not fit.arbitrage.is_arbitrage_free:
        raise ArbitrageError(fit.arbitrage)

    surface = fit.surface
    front = surface.slices[0]
    front_w, front_dw, _ = total_variance_derivatives(front, _K_ATM)
    front_w0 = float(front_w[0])
    if front_w0 <= 0.0:
        raise ValueError(
            f"front slice (T={front.maturity}) has non-positive total variance "
            f"at the money ({front_w0}); cannot be a fitted, checked surface"
        )
    level = math.sqrt(front_w0 / front.maturity)
    skew = float(front_dw[0]) / (2.0 * front.maturity * level)

    back = surface.slices[-1]
    if back is front:
        term_slope = float("nan")
        back_maturity = None
    else:
        back_w, _, _ = total_variance_derivatives(back, _K_ATM)
        back_w0 = float(back_w[0])
        if back_w0 <= 0.0:
            raise ValueError(
                f"back slice (T={back.maturity}) has non-positive total variance "
                f"at the money ({back_w0}); cannot be a fitted, checked surface"
            )
        back_level = math.sqrt(back_w0 / back.maturity)
        term_slope = back_level - level
        back_maturity = back.maturity

    return VolRegimeFeatures(
        level=level,
        skew=skew,
        term_slope=term_slope,
        front_maturity=front.maturity,
        back_maturity=back_maturity,
    )
