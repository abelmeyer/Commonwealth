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
``AggregateCostModel`` below (used via ``arena.engine.make_production_engine``)
is the production wiring point at the real ``costs`` package Track H builds.
"""
from __future__ import annotations

from typing import Callable, Mapping, Optional, Protocol, Tuple

from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams
from costs.aggregate import cost as _aggregate_cost


class CostModel(Protocol):
    """Structural type for the injected cost callable (SPEC §6)."""

    def __call__(
        self, asset: str, size: float, urgency: float, tod: float
    ) -> Tuple[float, float]:
        """Return (bps_expected, bps_std) for a trade of this size/urgency/tod."""
        ...


class AggregateCostModel:
    """Adapts Track H's ``costs.aggregate.cost`` to this module's ``CostModel``.

    ``costs.aggregate.cost`` IS the SPEC §6 aggregate the docstring above
    promises production wiring for — but its concrete unit conventions
    differ from what the Engine calls a ``CostModel`` with, and both
    differences are silent (same argument count, wrong meaning) rather than
    something that would raise on its own:

    * **size.** The Engine passes ``order.size`` — asset units (SPEC §6,
      ``arena.orders.Order``). ``costs.aggregate.cost`` wants USD notional
      (its own docstring: "order notional in USD, same units as ``adv_usd``").
      Converted here via ``size * price``, where ``price`` comes from
      ``price_lookup`` — deliberately NOT a second, independently-updated
      price tracker, because two trackers of "the current price" for the
      same asset can drift; see ``arena.engine.make_production_engine``,
      which wires ``price_lookup`` to the identical ``MidPriceTracker``
      instance the Engine itself prices fills against.
    * **tod.** The Engine computes ``tod`` as a fraction of the UTC day in
      [0, 1) (``arena.engine._time_of_day``). ``costs.aggregate.cost`` wants
      the UTC hour as an int 0-23. Converted here via ``int(tod * 24)``,
      clamped to [0, 23] as a defensive guard against a tod of exactly 1.0
      (not reachable from ``_time_of_day`` today, but not this adapter's
      job to assume forever).

    Raises ``ValueError`` if ``price_lookup`` has no price yet for the
    asset — mirroring the Engine's own "no reference price yet" guard in
    ``Engine._execute``, since this adapter cannot convert size to notional
    without one.
    """

    def __init__(
        self,
        price_lookup: Callable[[str], Optional[float]],
        params: Mapping[str, AssetCostParams] = DEFAULT_ASSET_PARAMS,
    ) -> None:
        self._price_lookup = price_lookup
        self._params = params

    def __call__(
        self, asset: str, size: float, urgency: float, tod: float
    ) -> Tuple[float, float]:
        price = self._price_lookup(asset)
        if price is None:
            raise ValueError(
                f"AggregateCostModel: no reference price yet for {asset!r} — "
                "price_lookup must be wired to the same tracker the Engine "
                "prices fills against (arena.engine.make_production_engine)"
            )
        notional = size * price
        hour = min(23, max(0, int(tod * 24)))
        estimate = _aggregate_cost(asset, notional, urgency, hour, params=self._params)
        return estimate.bps_expected, estimate.bps_std
