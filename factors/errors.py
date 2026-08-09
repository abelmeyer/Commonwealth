"""Exception taxonomy for the factors package (SPEC §11).

Mirrors the ``allocator``/``observatory`` convention: every failure mode
raises a subclass of :class:`FactorsError` rather than returning a silent
default. A factor model that quietly substitutes zero for "cannot be
computed" would make a risk number look more certain than it is, which is
the opposite of what SPEC §11 asks for.
"""
from __future__ import annotations


class FactorsError(Exception):
    """Base class for every error this package raises."""


class TwoTimestampViolation(FactorsError):
    """A row claims ``known_ts < event_ts`` — knowledge before occurrence."""


class InsufficientDataError(FactorsError):
    """Not enough assets, periods, or overlapping observations for the
    statistic asked of them (e.g. a cross-sectional regression with fewer
    assets than factors, or a covariance from a single observation)."""
