"""SVI volatility-surface fitting (SPEC §14).

SPEC §14 asks for SVI (or spline) surfaces fitted to listed option quotes.
This module supplies the parameterisation, the slice fitter, and the surface
container; ``options_lab.arbitrage`` supplies the sanity check that says
whether the result is a surface anyone should price off. The fitter always
runs that check and hands back its verdict — a fitted surface never escapes
this module without one attached.

Coordinates throughout are Gatheral's: log-forward-moneyness ``k = log(K/F)``
and total implied variance ``w(k) = sigma_BS(k)**2 * T``. Total variance is
the coordinate in which the no-arbitrage conditions are clean statements
(``arbitrage``), and log-FORWARD-moneyness rather than log-strike is what
makes the calendar condition true under non-zero carry.

Raw SVI (Gatheral 2004):

    w(k) = a + b * ( rho * (k - m) + sqrt((k - m)**2 + sigma**2) )

with ``b >= 0``, ``|rho| < 1``, ``sigma > 0``, and ``a + b*sigma*sqrt(1-rho^2)
>= 0`` (the minimum of ``w``, which must be non-negative for the slice to be a
variance curve at all). Note this constraint set does NOT rule out butterfly
arbitrage — that is a strictly stronger condition on the same five numbers,
and catching it is the arbitrage check's job, not the fit's.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import numpy as np

from ._numerics import nelder_mead

if TYPE_CHECKING:  # avoids the arbitrage -> vol_surface -> arbitrage import cycle
    from .arbitrage import ArbitrageReport

# rho is stored strictly inside (-1, 1): rho = +-1 degenerates the smile into a
# straight line in one wing and makes several downstream derivatives singular.
_RHO_LIMIT = 1.0 - 1e-12


class SliceLike(Protocol):
    """What the surface container and the arbitrage checks need from a slice.

    Deliberately narrow: an arbitrage check must be runnable against a smile
    that no SVI parameterisation can produce, including a deliberately
    arbitrageable one. Anything that can report a maturity and a total
    variance as a function of log-moneyness qualifies.
    """

    maturity: float

    def total_variance(self, k: np.ndarray) -> np.ndarray: ...


@dataclass(frozen=True)
class SVIParams:
    a: float
    b: float
    rho: float
    m: float
    sigma: float

    def __post_init__(self) -> None:
        if self.b < 0.0:
            raise ValueError(f"b must be non-negative, got {self.b}")
        if not -1.0 < self.rho < 1.0:
            raise ValueError(f"rho must lie strictly inside (-1, 1), got {self.rho}")
        if self.sigma <= 0.0:
            raise ValueError(f"sigma must be positive, got {self.sigma}")
        if self.min_total_variance < -1e-12:
            raise ValueError(
                f"minimum total variance {self.min_total_variance} is negative — "
                f"these parameters do not describe a variance curve"
            )

    @property
    def min_total_variance(self) -> float:
        """``min_k w(k)``, attained where the hyperbola turns over."""
        return self.a + self.b * self.sigma * math.sqrt(1.0 - self.rho * self.rho)

    def total_variance(self, k: np.ndarray) -> np.ndarray:
        x = np.asarray(k, dtype=float) - self.m
        return self.a + self.b * (self.rho * x + np.sqrt(x * x + self.sigma * self.sigma))

    def d_total_variance(self, k: np.ndarray) -> np.ndarray:
        x = np.asarray(k, dtype=float) - self.m
        return self.b * (self.rho + x / np.sqrt(x * x + self.sigma * self.sigma))

    def d2_total_variance(self, k: np.ndarray) -> np.ndarray:
        x = np.asarray(k, dtype=float) - self.m
        root = np.sqrt(x * x + self.sigma * self.sigma)
        return self.b * self.sigma * self.sigma / (root * root * root)

    def as_tuple(self) -> tuple[float, float, float, float, float]:
        return (self.a, self.b, self.rho, self.m, self.sigma)


@dataclass(frozen=True)
class SVISlice:
    """One maturity of an SVI surface."""

    maturity: float
    forward: float
    params: SVIParams

    def __post_init__(self) -> None:
        if self.maturity <= 0.0:
            raise ValueError(f"maturity must be positive, got {self.maturity}")
        if self.forward <= 0.0:
            raise ValueError(f"forward must be positive, got {self.forward}")

    def total_variance(self, k: np.ndarray) -> np.ndarray:
        return self.params.total_variance(k)

    def d_total_variance(self, k: np.ndarray) -> np.ndarray:
        return self.params.d_total_variance(k)

    def d2_total_variance(self, k: np.ndarray) -> np.ndarray:
        return self.params.d2_total_variance(k)

    def implied_vol(self, k: np.ndarray) -> np.ndarray:
        return np.sqrt(self.total_variance(k) / self.maturity)

    def log_moneyness(self, strike: np.ndarray) -> np.ndarray:
        return np.log(np.asarray(strike, dtype=float) / self.forward)

    def implied_vol_at_strike(self, strike: np.ndarray) -> np.ndarray:
        return self.implied_vol(self.log_moneyness(strike))


@dataclass(frozen=True)
class SmileSlice:
    """A slice defined by an arbitrary implied-vol function of log-moneyness.

    The escape hatch from SVI. It exists so a caller can express a smile the
    parameterisation cannot — most importantly a deliberately arbitrageable
    one, which is how the arbitrage checks get tested against known answers
    instead of against themselves. Derivatives of total variance are taken by
    finite difference (``arbitrage`` handles that), since ``vol_fn`` is opaque.
    """

    maturity: float
    vol_fn: Callable[[np.ndarray], np.ndarray]
    forward: float = 1.0

    def __post_init__(self) -> None:
        if self.maturity <= 0.0:
            raise ValueError(f"maturity must be positive, got {self.maturity}")

    def total_variance(self, k: np.ndarray) -> np.ndarray:
        vol = np.asarray(self.vol_fn(np.asarray(k, dtype=float)), dtype=float)
        return vol * vol * self.maturity

    def implied_vol(self, k: np.ndarray) -> np.ndarray:
        return np.asarray(self.vol_fn(np.asarray(k, dtype=float)), dtype=float)


@dataclass(frozen=True)
class VolSurface:
    """Slices ordered by maturity, with total variance interpolated between them."""

    slices: tuple[SliceLike, ...]

    def __post_init__(self) -> None:
        if not self.slices:
            raise ValueError("a surface needs at least one slice")
        ordered = tuple(sorted(self.slices, key=lambda s: s.maturity))
        maturities = [s.maturity for s in ordered]
        if len(set(maturities)) != len(maturities):
            raise ValueError(f"duplicate maturities in surface: {maturities}")
        object.__setattr__(self, "slices", ordered)

    @property
    def maturities(self) -> tuple[float, ...]:
        return tuple(s.maturity for s in self.slices)

    def slice_at(self, maturity: float) -> SliceLike:
        for candidate in self.slices:
            if candidate.maturity == maturity:
                return candidate
        raise KeyError(f"no slice at maturity {maturity}; have {self.maturities}")

    def total_variance(self, k: np.ndarray, maturity: float) -> np.ndarray:
        """Total variance at ``(k, maturity)``, linearly interpolated in maturity.

        Linear-in-total-variance is the interpolation that preserves the
        calendar condition: if two neighbouring slices satisfy ``w2 >= w1``
        pointwise then so does every convex combination of them, so
        interpolation cannot introduce a calendar arbitrage that the slices
        themselves do not have. Interpolating implied *volatility* instead
        would not have that property.

        Extrapolation beyond the quoted maturities is refused rather than
        guessed: the wings of a surface are where a wrong number does the most
        damage, and the caller knows what their book needs there.
        """
        k = np.asarray(k, dtype=float)
        maturities = self.maturities
        if maturity < maturities[0] or maturity > maturities[-1]:
            raise ValueError(
                f"maturity {maturity} is outside the fitted range "
                f"[{maturities[0]}, {maturities[-1]}]; this surface does not extrapolate"
            )
        for candidate in self.slices:
            if candidate.maturity == maturity:
                return np.asarray(candidate.total_variance(k), dtype=float)
        upper_index = next(i for i, t in enumerate(maturities) if t > maturity)
        lower, upper = self.slices[upper_index - 1], self.slices[upper_index]
        span = upper.maturity - lower.maturity
        weight = (maturity - lower.maturity) / span
        w_lower = np.asarray(lower.total_variance(k), dtype=float)
        w_upper = np.asarray(upper.total_variance(k), dtype=float)
        return (1.0 - weight) * w_lower + weight * w_upper

    def implied_vol(self, k: np.ndarray, maturity: float) -> np.ndarray:
        return np.sqrt(self.total_variance(k, maturity) / maturity)

    def slice_view(self, maturity: float) -> SmileSlice:
        """The interpolated smile at ``maturity``, as a slice in its own right.

        Needed because interpolating between two butterfly-free slices does
        NOT guarantee a butterfly-free result — the implied density is not
        linear in total variance, so a convex combination of two non-negative
        densities in ``w``-space is not itself a density. (The calendar
        condition IS inherited; see ``total_variance``.) This is how
        ``arbitrage.check_arbitrage`` reaches maturities between the quotes
        when a caller asks it to.
        """
        return SmileSlice(
            maturity=maturity,
            vol_fn=lambda k, t=maturity: self.implied_vol(k, t),
            forward=getattr(self.slices[0], "forward", 1.0),
        )


# ---------------------------------------------------------------------------
# Quotes and the fit
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SliceQuotes:
    """Market implied vols for one expiry."""

    maturity: float
    forward: float
    strikes: np.ndarray
    implied_vols: np.ndarray
    weights: np.ndarray | None = None

    def __post_init__(self) -> None:
        strikes = np.asarray(self.strikes, dtype=float)
        vols = np.asarray(self.implied_vols, dtype=float)
        if strikes.ndim != 1 or vols.shape != strikes.shape:
            raise ValueError(
                f"strikes and implied_vols must be matching 1-D arrays, "
                f"got {strikes.shape} and {vols.shape}"
            )
        if strikes.size < 5:
            raise ValueError(
                f"raw SVI has five parameters; fitting {strikes.size} quotes is "
                f"under-determined. Supply at least 5 strikes."
            )
        if np.any(strikes <= 0.0) or np.any(vols <= 0.0):
            raise ValueError("strikes and implied vols must all be positive")
        if self.maturity <= 0.0 or self.forward <= 0.0:
            raise ValueError("maturity and forward must be positive")
        if self.weights is None:
            weights = np.ones_like(strikes)
        else:
            weights = np.asarray(self.weights, dtype=float)
            if weights.shape != strikes.shape:
                raise ValueError("weights must match strikes in shape")
            if np.any(weights < 0.0) or not np.any(weights > 0.0):
                raise ValueError("weights must be non-negative with at least one positive")
        object.__setattr__(self, "strikes", strikes)
        object.__setattr__(self, "implied_vols", vols)
        object.__setattr__(self, "weights", weights)

    @property
    def log_moneyness(self) -> np.ndarray:
        return np.log(self.strikes / self.forward)

    @property
    def total_variance(self) -> np.ndarray:
        return self.implied_vols * self.implied_vols * self.maturity


@dataclass(frozen=True)
class SliceFit:
    slice: SVISlice
    vol_rmse: float
    objective: float
    iterations: int
    converged: bool


@dataclass(frozen=True)
class SurfaceFit:
    surface: VolSurface
    slice_fits: tuple[SliceFit, ...]
    arbitrage: "ArbitrageReport"

    @property
    def is_arbitrage_free(self) -> bool:
        return self.arbitrage.is_arbitrage_free

    @property
    def vol_rmse(self) -> float:
        """Root-mean-square vol error across every quote in every slice."""
        squares = [fit.vol_rmse ** 2 for fit in self.slice_fits]
        return math.sqrt(sum(squares) / len(squares)) if squares else 0.0


# The (m, sigma) starting points for the outer search, as multiples of the
# spread of the quoted log-moneyness. SVI's objective is not convex in
# (m, sigma) and a single start can settle into a visibly wrong smile; three
# starts spanning "narrow / typical / wide" curvature is enough in practice and
# costs three runs of a two-parameter simplex.
_SIGMA_START_MULTIPLES = (0.25, 1.0, 3.0)


def fit_svi_slice(quotes: SliceQuotes, *, max_iterations: int = 400) -> SliceFit:
    """Fit raw SVI to one expiry's quotes by weighted least squares in total variance.

    Uses Zeliade's quasi-explicit calibration (Zeliade Systems white paper,
    2009): for FIXED ``(m, sigma)`` the substitution ``y = (k - m) / sigma``
    turns raw SVI into

        w = a + d * y + c * sqrt(y**2 + 1),   c = b*sigma,  d = rho*b*sigma

    which is *linear* in ``(a, d, c)``. So only two of the five parameters need
    a nonlinear search; the other three fall out of a three-variable least
    squares at every trial point. That is both far more robust than throwing
    all five at a simplex and much cheaper, and it is why no gradient-based
    optimiser (hence no scipy) is needed here.

    Fitting in total variance rather than in vol weights each quote by roughly
    ``2*sigma*T``, which is close to weighting by vega — the sensible thing,
    since a basis point of vol on a low-vega wing strike is not worth the same
    as one at the money. Pass explicit ``weights`` to override.
    """
    k = quotes.log_moneyness
    w_target = quotes.total_variance
    sqrt_weights = np.sqrt(np.asarray(quotes.weights, dtype=float))
    w_max = float(np.max(w_target))

    def objective(params: np.ndarray) -> float:
        m, log_sigma = float(params[0]), float(params[1])
        # log-parameterised so the simplex cannot propose sigma <= 0, and
        # clamped so a runaway simplex cannot produce inf/0 and poison the fit.
        sigma = math.exp(min(max(log_sigma, -12.0), 3.0))
        _, sse = _fit_linear_part(k, w_target, sqrt_weights, m, sigma, w_max)
        return sse

    k_centre = float(np.average(k, weights=quotes.weights))
    k_spread = float(np.std(k)) or 0.1

    best: tuple[float, np.ndarray, int, bool] | None = None
    for multiple in _SIGMA_START_MULTIPLES:
        start = np.array([k_centre, math.log(max(k_spread * multiple, 1e-4))])
        result = nelder_mead(objective, start, step=0.25, max_iterations=max_iterations)
        if best is None or result.fun < best[0]:
            best = (result.fun, result.x, result.iterations, result.converged)
    assert best is not None
    sse, x_best, iterations, converged = best

    m = float(x_best[0])
    sigma = math.exp(min(max(float(x_best[1]), -12.0), 3.0))
    (a, d, c), _ = _fit_linear_part(k, w_target, sqrt_weights, m, sigma, w_max)

    b = float(c) / sigma
    rho = 0.0 if c <= 0.0 else min(max(float(d) / float(c), -_RHO_LIMIT), _RHO_LIMIT)
    params = SVIParams(a=float(a), b=b, rho=rho, m=m, sigma=sigma)
    fitted = SVISlice(maturity=quotes.maturity, forward=quotes.forward, params=params)

    fitted_vols = fitted.implied_vol(k)
    vol_rmse = float(np.sqrt(np.mean((fitted_vols - quotes.implied_vols) ** 2)))
    return SliceFit(
        slice=fitted,
        vol_rmse=vol_rmse,
        objective=float(sse),
        iterations=iterations,
        converged=converged,
    )


def fit_svi_surface(
    quotes: Sequence[SliceQuotes],
    *,
    max_iterations: int = 400,
    require_no_arbitrage: bool = False,
    **check_kwargs: object,
) -> SurfaceFit:
    """Fit every expiry independently, then run the arbitrage check on the result.

    Slices are fitted independently — the fit imposes no cross-maturity
    constraint — so the calendar condition is something the result is *tested*
    for, not something it is guaranteed by construction. That is the honest
    arrangement: a check that cannot fail proves nothing, and a market whose
    own quotes cross in maturity should produce a surface that says so rather
    than one that has been quietly bent into shape.

    ``require_no_arbitrage=True`` turns a violation into an ``ArbitrageError``
    for callers who would rather not have the option of ignoring it.
    """
    from .arbitrage import ArbitrageError, check_arbitrage  # circular at module scope

    if not quotes:
        raise ValueError("need at least one slice of quotes")
    fits = tuple(fit_svi_slice(q, max_iterations=max_iterations) for q in quotes)
    surface = VolSurface(slices=tuple(fit.slice for fit in fits))
    report = check_arbitrage(surface, **check_kwargs)  # type: ignore[arg-type]
    result = SurfaceFit(surface=surface, slice_fits=fits, arbitrage=report)
    if require_no_arbitrage and not report.is_arbitrage_free:
        raise ArbitrageError(report)
    return result


def _project_linear_params(x: np.ndarray, w_max: float) -> np.ndarray:
    """Project ``(a, d, c)`` onto the SVI feasible set.

    The set is a product of two simple pieces, so the projection is the
    product of the two projections:

    - ``0 <= a <= w_max``: a clip. The upper bound is Zeliade's — no SVI
      asymptote should sit above the largest variance actually quoted.
    - ``|d| <= c``: the two-dimensional second-order cone, which encodes
      ``|rho| <= 1`` and ``b >= 0`` at once. Projection onto it is closed
      form: keep the point if it is inside, collapse to the origin if it is in
      the polar cone, otherwise move to the nearest boundary ray.
    """
    a, d, c = float(x[0]), float(x[1]), float(x[2])
    a = min(max(a, 0.0), w_max)
    if c >= abs(d):
        pass
    elif c <= -abs(d):
        d, c = 0.0, 0.0
    else:
        t = 0.5 * (abs(d) + c)
        d, c = math.copysign(t, d), t
    return np.array([a, d, c])


def _fit_linear_part(
    k: np.ndarray,
    w_target: np.ndarray,
    sqrt_weights: np.ndarray,
    m: float,
    sigma: float,
    w_max: float,
    *,
    max_iterations: int = 2000,
) -> tuple[np.ndarray, float]:
    """Constrained weighted least squares for ``(a, d, c)`` at fixed ``(m, sigma)``.

    The unconstrained solution is exact and is usually already feasible, in
    which case it is returned as-is. When it is not, the problem is a convex
    QP over a set with a cheap projection, so projected gradient descent at the
    Lipschitz step ``1/L`` converges to the constrained optimum; a few thousand
    iterations on three variables is microseconds.
    """
    y = (k - m) / sigma
    design = np.column_stack([np.ones_like(y), y, np.sqrt(y * y + 1.0)])
    weighted_design = design * sqrt_weights[:, None]
    weighted_target = w_target * sqrt_weights

    unconstrained, *_ = np.linalg.lstsq(weighted_design, weighted_target, rcond=None)
    projected = _project_linear_params(unconstrained, w_max)
    if np.allclose(unconstrained, projected, rtol=0.0, atol=1e-14):
        residual = weighted_design @ projected - weighted_target
        return projected, float(residual @ residual)

    hessian = weighted_design.T @ weighted_design
    gradient_offset = weighted_design.T @ weighted_target
    lipschitz = 2.0 * float(np.linalg.eigvalsh(hessian)[-1])
    if lipschitz <= 0.0:
        residual = weighted_design @ projected - weighted_target
        return projected, float(residual @ residual)
    step = 1.0 / lipschitz

    x = projected
    for _ in range(max_iterations):
        gradient = 2.0 * (hessian @ x - gradient_offset)
        x_next = _project_linear_params(x - step * gradient, w_max)
        if np.max(np.abs(x_next - x)) < 1e-14 * (1.0 + np.max(np.abs(x))):
            x = x_next
            break
        x = x_next

    residual = weighted_design @ x - weighted_target
    return x, float(residual @ residual)


def quotes_from_slice(
    source: SliceLike, strikes: np.ndarray, forward: float = 1.0
) -> SliceQuotes:
    """Sample a slice at ``strikes`` and return the result as quotes.

    Round-tripping a known surface through the fitter is the only way to check
    a calibration against a known answer, so building quotes from a slice is
    part of the module rather than test scaffolding.
    """
    strikes = np.asarray(strikes, dtype=float)
    k = np.log(strikes / forward)
    total_variance = np.asarray(source.total_variance(k), dtype=float)
    return SliceQuotes(
        maturity=source.maturity,
        forward=forward,
        strikes=strikes,
        implied_vols=np.sqrt(total_variance / source.maturity),
    )
