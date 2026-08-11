"""The locked holdout, made enforceable (RULES §1; red-team finding H2).

This package is the one place the project's holdout rule exists as code:
:func:`crystallize` turns a registration into dates (the "manifest snapshots
its exact holdout dates at entry" clause), and :class:`HoldoutBoundary`
answers the only question a reader ever needs — *would this window touch the
holdout?* — with a raise.

Nothing here reads data, and nothing that reads data may compute its own
boundary: readers accept a boundary, they never construct one. That asymmetry
is the design. A reader that could build its own boundary could build a
convenient one.

See ``cornucopia.loaders.pit.PITLoader(holdout=...)`` and
``districts.d2.district.D2District(holdout=...)`` for the enforcement points.
"""
from .boundary import (
    D1_HISTORICAL_LOCKED_FRACTION,
    D2_HOLDOUT_END,
    D2_HOLDOUT_START,
    DISTRICTS,
    MANIFEST_KEY,
    HoldoutBoundary,
    HoldoutReachError,
    boundary_from_manifest,
    crystallize,
)

__all__ = [
    "D1_HISTORICAL_LOCKED_FRACTION",
    "D2_HOLDOUT_END",
    "D2_HOLDOUT_START",
    "DISTRICTS",
    "MANIFEST_KEY",
    "HoldoutBoundary",
    "HoldoutReachError",
    "boundary_from_manifest",
    "crystallize",
]
