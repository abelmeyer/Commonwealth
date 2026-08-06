"""Cost model injection point (SPEC §6, Track G/H boundary).

Arena does not implement fees, slippage, or market impact — that is the
Track H ``costs/`` package, deliberately kept out of this package so the two
never share code, only this interface. The Engine takes any callable
matching the SPEC §6 aggregate signature:

    cost(asset, size, urgency, tod) -> (bps_expected, bps_std)

where ``size`` is the trade size in asset units (always > 0), ``urgency`` is
a caller-chosen value in [0, 1] (0 = passive/patient, 1 = must-fill-now),
and ``tod`` is time-of-day as a fraction of the UTC day in [0, 1) — i.e.
``known_ts.hour/24 + known_ts.minute/1440 + known_ts.second/86400`` — since
intraday liquidity patterns are tod-dependent (SPEC §6). The return is
(expected cost in basis points, standard deviation of that cost in basis
points); the Engine applies ``bps_expected`` as directional slippage against
the reference price (buys pay up, sells receive less) and records
``bps_std`` on the Fill for downstream cost-attribution reporting — it is
not used to inject synthetic randomness into fills here (that would be
Track G presuming a distributional shape that is Track H's call to make).

Tests in ``tests/arena/`` use a trivial fake (``tests/arena/fakes.py``);
production wiring point at the real ``costs`` package Track H builds.
"""
from __future__ import annotations

from typing import Protocol, Tuple


class CostModel(Protocol):
    """Structural type for the injected cost callable (SPEC §6)."""

    def __call__(
        self, asset: str, size: float, urgency: float, tod: float
    ) -> Tuple[float, float]:
        """Return (bps_expected, bps_std) for a trade of this size/urgency/tod."""
        ...
