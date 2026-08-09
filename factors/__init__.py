"""The factors package: Barra-lite factor models + attribution (SPEC §11).

Track BA's scope (``docs/parallel-tracks.md``): a cross-sectional factor
model for D1's implementable exposure subset — market, size, momentum,
carry (see :mod:`factors.exposures` for why sector and realized-vol are out
of scope this round) — Ledoit-Wolf covariance shrinkage
(:mod:`factors.covariance`), and a factor attribution function
(:mod:`factors.attribution`) ready to run on any judged tribute's returns.
The two-timestamp rule (:mod:`factors.timeseries`) applies throughout:
every exposure is computed strictly from data knowable as of the exposure
date, never from data that only became known later.

This package is self-contained by design, matching ``observatory`` and
``allocator``: it imports nothing from the rest of this repository, only
``numpy``/``pandas`` (already in ``requirements-core.txt``). Nothing here
touches capital, orders, or live evidence — it is pure read-only analytics
over return series a caller supplies.

Pipeline, end to end::

    from factors import exposures, model, covariance, attribution

    # 1. Per-period cross-sectional exposures (market/size/momentum/carry),
    #    from PIT price/volume/funding frames for the assets in scope.
    cross_section = exposures.cross_sectional_exposures(
        prices, eval_ts, window=window, return_freq=freq, volumes=volumes, funding=funding,
    )

    # 2. Cross-sectional regression -> factor returns + residuals, one
    #    period at a time (needs > K assets per period to be identified).
    factor_returns, residuals = model.estimate_factor_return_panel(
        exposures_by_period, returns_by_period,
    )

    # 3. Ledoit-Wolf-shrunk factor covariance + idiosyncratic variance ->
    #    the asset-level risk model SPEC §11 asks the pod optimizer to consume.
    factor_sigma, shrinkage = covariance.factor_covariance(factor_returns)
    idio_var = covariance.idiosyncratic_variance(residuals)
    asset_sigma = covariance.factor_model_covariance(cross_section, factor_sigma, idio_var)

    # 4. Attribute any judged tribute's own return series against the same
    #    factor-return panel: how much is beta, how much is alpha.
    result = attribution.attribute_returns(tribute_returns, factor_returns)
    result.is_repackaged_beta  # True if the factors explain most of the variance
"""
from __future__ import annotations

from .attribution import AttributionResult, attribute_returns
from .covariance import (
    factor_covariance,
    factor_model_covariance,
    idiosyncratic_variance,
    ledoit_wolf_shrinkage,
    sample_covariance,
)
from .errors import FactorsError, InsufficientDataError, TwoTimestampViolation
from .exposures import (
    CARRY,
    FACTOR_NAMES,
    MARKET,
    MOMENTUM,
    SIZE,
    carry_exposure,
    cross_sectional_exposures,
    market_beta,
    market_composite_returns,
    momentum_exposure,
    size_exposure,
)
from .model import estimate_factor_return_panel, estimate_period_factor_returns
from .timeseries import as_of, bucketed_returns, trailing_window, validate_pit_frame

__all__ = [
    # exposures
    "FACTOR_NAMES",
    "MARKET",
    "SIZE",
    "MOMENTUM",
    "CARRY",
    "momentum_exposure",
    "carry_exposure",
    "size_exposure",
    "market_beta",
    "market_composite_returns",
    "cross_sectional_exposures",
    # cross-sectional model
    "estimate_period_factor_returns",
    "estimate_factor_return_panel",
    # covariance
    "sample_covariance",
    "ledoit_wolf_shrinkage",
    "factor_covariance",
    "idiosyncratic_variance",
    "factor_model_covariance",
    # attribution
    "AttributionResult",
    "attribute_returns",
    # PIT contract
    "validate_pit_frame",
    "as_of",
    "trailing_window",
    "bucketed_returns",
    # errors
    "FactorsError",
    "TwoTimestampViolation",
    "InsufficientDataError",
]
