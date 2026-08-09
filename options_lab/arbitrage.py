"""Static-arbitrage checks for a fitted volatility surface (SPEC §14).

A least-squares fit to market quotes has no idea what a probability is. It can
— and on real, noisy option chains routinely does — produce a smile whose
implied risk-neutral density goes negative, or a term structure in which a
longer-dated option is worth less than a shorter-dated one at the same
moneyness. Both are free money in the model, and any research result computed
on such a surface (a variance risk premium, a skew-vs-funding regression) is
measuring the fitter's artefacts. This module is the gate: nothing leaves
``vol_surface.fit_svi_surface`` without passing through it.

Two conditions, both stated on total variance ``w(k, T)`` in log-forward-
moneyness ``k = log(K/F)``:

**Butterfly (no negative density).** Within one maturity, call prices must be
convex in strike — equivalently the implied risk-neutral density must be
non-negative everywhere. Gatheral & Jacquier (2014), "Arbitrage-free SVI
volatility surfaces", express the density in the surface's own coordinates:

    g(k) = (1 - k*w'(k) / (2*w(k)))**2 - (w'(k)**2 / 4) * (1/w(k) + 1/4) + w''(k)/2

    density(k) = g(k) / sqrt(2*pi*w(k)) * exp(-d2(k)**2 / 2)

The prefactor is strictly positive, so the slice is butterfly-free exactly
when ``g(k) >= 0`` for all ``k``. Working in ``g`` rather than differencing
prices keeps the test scale-free and diagnosable: ``g`` is O(1), so how
negative it goes is directly interpretable.

**Calendar (no negative forward variance).** Across maturities, total variance
must be non-decreasing in ``T`` at fixed ``k``: ``w(k, T2) >= w(k, T1)`` for
``T2 > T1``. Note "at fixed log-FORWARD-moneyness". Comparing at fixed strike
instead is a different — and, under non-zero carry, wrong — condition, because
the forward moves between the two expiries and the two options are then no
longer the same point of the smile.

Both are necessary conditions checked on a finite grid of ``k``. A violation
found is a violation; no violation found on the grid is evidence, not proof.
The grid default spans +-1.5 in log-moneyness, which is roughly 0.22x to 4.5x
the forward — past the last strike anyone quotes.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .vol_surface import SliceLike, VolSurface

DEFAULT_K_RANGE = (-1.5, 1.5)
DEFAULT_N_POINTS = 301

# Central-difference step for w' and w'' on slices that expose no analytic
# derivative. With w of order 1e-2 and double precision, the cancellation error
# in the second difference is about 4*eps*w / h**2 ~ 1e-18 / h**2, while the
# truncation error is O(h**2 * w''''). h = 1e-4 puts the first at ~1e-10 and
# keeps the second negligible for any smile with curvature on a 0.01-in-k
# scale, which is finer than any real smile.
_FD_STEP = 1e-4

# Butterfly tolerance: g is dimensionless and O(1), and the noise floor above
# propagates into g/2, so ~1e-10 is the smallest violation distinguishable from
# arithmetic. 1e-8 is two decades above that — it will not fire on a clean
# surface, and a real negative density is orders of magnitude larger than this
# (the arbitrageable examples in the test suite reach g ~ -0.1). It is a noise
# floor, not a sensitivity knob.
DEFAULT_BUTTERFLY_TOL = 1e-8

# Calendar tolerance: this is a plain subtraction of two total variances of
# order 1e-2, so its error is a few ulp, ~1e-17. 1e-12 is far above that and
# far below any economically meaningful crossing (one basis point of vol on a
# 20-vol one-year slice moves w by ~4e-5).
DEFAULT_CALENDAR_TOL = 1e-12


@dataclass(frozen=True)
class ArbitrageViolation:
    """One grid point at which a no-arbitrage condition fails."""

    kind: str  # "butterfly" | "calendar"
    maturity: float
    log_moneyness: float
    value: float  # the quantity that should have been non-negative
    detail: str

    def __str__(self) -> str:
        return (
            f"{self.kind} at T={self.maturity:.4f}, k={self.log_moneyness:+.4f}: "
            f"{self.value:.3e} ({self.detail})"
        )


class ArbitrageError(ValueError):
    """Raised when a surface that was required to be arbitrage-free is not."""

    def __init__(self, report: "ArbitrageReport") -> None:
        super().__init__(report.summary())
        self.report = report


@dataclass(frozen=True)
class ArbitrageReport:
    violations: tuple[ArbitrageViolation, ...]
    n_points_checked: int
    k_range: tuple[float, float]

    @property
    def is_arbitrage_free(self) -> bool:
        return not self.violations

    def of_kind(self, kind: str) -> tuple[ArbitrageViolation, ...]:
        return tuple(v for v in self.violations if v.kind == kind)

    @property
    def worst(self) -> ArbitrageViolation | None:
        """The most negative violation, or None if the surface is clean."""
        return min(self.violations, key=lambda v: v.value) if self.violations else None

    def summary(self) -> str:
        if self.is_arbitrage_free:
            return (
                f"arbitrage-free on {self.n_points_checked} points "
                f"over k in [{self.k_range[0]}, {self.k_range[1]}]"
            )
        butterflies = len(self.of_kind("butterfly"))
        calendars = len(self.of_kind("calendar"))
        return (
            f"{len(self.violations)} arbitrage violations "
            f"({butterflies} butterfly, {calendars} calendar) on "
            f"{self.n_points_checked} points over k in "
            f"[{self.k_range[0]}, {self.k_range[1]}]; worst: {self.worst}"
        )


def total_variance_derivatives(
    slice_: SliceLike, k: np.ndarray, *, step: float = _FD_STEP
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(w, w', w'')`` at ``k``, analytically where the slice can and by difference otherwise."""
    k = np.asarray(k, dtype=float)
    w = np.asarray(slice_.total_variance(k), dtype=float)
    d1 = getattr(slice_, "d_total_variance", None)
    d2 = getattr(slice_, "d2_total_variance", None)
    if d1 is not None and d2 is not None:
        return w, np.asarray(d1(k), dtype=float), np.asarray(d2(k), dtype=float)
    w_up = np.asarray(slice_.total_variance(k + step), dtype=float)
    w_down = np.asarray(slice_.total_variance(k - step), dtype=float)
    first = (w_up - w_down) / (2.0 * step)
    second = (w_up - 2.0 * w + w_down) / (step * step)
    return w, first, second


def butterfly_g(slice_: SliceLike, k: np.ndarray, *, step: float = _FD_STEP) -> np.ndarray:
    """Gatheral & Jacquier's ``g``: non-negative exactly when the slice has no butterfly arbitrage."""
    k = np.asarray(k, dtype=float)
    w, w1, w2 = total_variance_derivatives(slice_, k, step=step)
    if np.any(w <= 0.0):
        raise ValueError(
            f"total variance must be positive everywhere on the check grid; "
            f"minimum was {float(np.min(w))}"
        )
    return (
        (1.0 - k * w1 / (2.0 * w)) ** 2
        - (w1 * w1 / 4.0) * (1.0 / w + 0.25)
        + w2 / 2.0
    )


def risk_neutral_density(
    slice_: SliceLike, k: np.ndarray, *, step: float = _FD_STEP
) -> np.ndarray:
    """Implied density of log-strike. Same sign as ``butterfly_g`` by construction."""
    k = np.asarray(k, dtype=float)
    w, _, _ = total_variance_derivatives(slice_, k, step=step)
    g = butterfly_g(slice_, k, step=step)
    d2 = -k / np.sqrt(w) - 0.5 * np.sqrt(w)
    return g / np.sqrt(2.0 * math.pi * w) * np.exp(-0.5 * d2 * d2)


def butterfly_violations(
    slice_: SliceLike,
    k_grid: np.ndarray,
    *,
    tol: float = DEFAULT_BUTTERFLY_TOL,
    step: float = _FD_STEP,
) -> tuple[ArbitrageViolation, ...]:
    k_grid = np.asarray(k_grid, dtype=float)
    g = butterfly_g(slice_, k_grid, step=step)
    bad = np.flatnonzero(g < -tol)
    return tuple(
        ArbitrageViolation(
            kind="butterfly",
            maturity=float(slice_.maturity),
            log_moneyness=float(k_grid[i]),
            value=float(g[i]),
            detail="implied risk-neutral density is negative (call prices not convex in strike)",
        )
        for i in bad
    )


def calendar_violations(
    surface: VolSurface, k_grid: np.ndarray, *, tol: float = DEFAULT_CALENDAR_TOL
) -> tuple[ArbitrageViolation, ...]:
    """Adjacent-maturity total-variance crossings.

    Only adjacent pairs are compared: ``>=`` is transitive, so if every
    adjacent pair is ordered at a given ``k`` then every pair is, and checking
    all pairs would report the same problem many times over.
    """
    k_grid = np.asarray(k_grid, dtype=float)
    violations: list[ArbitrageViolation] = []
    for earlier, later in zip(surface.slices, surface.slices[1:]):
        w_earlier = np.asarray(earlier.total_variance(k_grid), dtype=float)
        w_later = np.asarray(later.total_variance(k_grid), dtype=float)
        difference = w_later - w_earlier
        for i in np.flatnonzero(difference < -tol):
            violations.append(
                ArbitrageViolation(
                    kind="calendar",
                    maturity=float(later.maturity),
                    log_moneyness=float(k_grid[i]),
                    value=float(difference[i]),
                    detail=(
                        f"total variance falls from T={earlier.maturity:.4f} "
                        f"({w_earlier[i]:.6f}) to T={later.maturity:.4f} ({w_later[i]:.6f})"
                    ),
                )
            )
    return tuple(violations)


def check_arbitrage(
    surface: VolSurface,
    *,
    k_range: tuple[float, float] = DEFAULT_K_RANGE,
    n_points: int = DEFAULT_N_POINTS,
    butterfly_tol: float = DEFAULT_BUTTERFLY_TOL,
    calendar_tol: float = DEFAULT_CALENDAR_TOL,
    fd_step: float = _FD_STEP,
    extra_maturities: Sequence[float] = (),
) -> ArbitrageReport:
    """Run both conditions over a grid of log-moneyness and report every failure.

    Reports all violations rather than short-circuiting on the first: where a
    surface breaks — one wing, or everywhere — is the diagnostic, and a fitter
    that has gone wrong in the left wing only is a different problem from one
    whose whole term structure is inverted.

    The butterfly condition is checked at the surface's own maturities. That is
    NOT automatically sufficient for the maturities in between: the calendar
    condition survives the surface's linear-in-total-variance interpolation but
    the butterfly condition does not, because the implied density is a
    nonlinear function of ``w``. Pass ``extra_maturities`` to check interpolated
    expiries as well — worth doing before pricing a book off dates that are not
    quoted.
    """
    if n_points < 3:
        raise ValueError(f"need at least 3 grid points, got {n_points}")
    lo, hi = k_range
    if not lo < hi:
        raise ValueError(f"k_range must be increasing, got {k_range!r}")
    k_grid = np.linspace(lo, hi, n_points)

    quoted = set(surface.maturities)
    slices = list(surface.slices)
    slices.extend(
        surface.slice_view(maturity) for maturity in extra_maturities if maturity not in quoted
    )

    violations: list[ArbitrageViolation] = []
    for slice_ in slices:
        violations.extend(butterfly_violations(slice_, k_grid, tol=butterfly_tol, step=fd_step))
    violations.extend(calendar_violations(surface, k_grid, tol=calendar_tol))
    return ArbitrageReport(
        violations=tuple(violations), n_points_checked=n_points, k_range=(lo, hi)
    )
