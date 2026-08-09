"""Exception taxonomy for the allocator (SPEC §11).

Every failure mode in this package raises a subclass of ``AllocatorError``.
Nothing here is recoverable by falling back to a default weight vector: an
allocator that silently substitutes a guess for a failed computation is a
capital risk, so the caller is always told, never soothed.
"""
from __future__ import annotations


class AllocatorError(Exception):
    """Base class for every error this package raises."""


class NotLiveEvidenceError(AllocatorError):
    """Raised when something that is not verified live evidence reaches an
    entry point that only accepts live evidence (SPEC §11: the allocator
    scales on LIVE performance, never backtest).

    This is the error behind deliverable (4): it fires on direct construction
    of a :class:`~allocator.performance.LiveTrackRecord`, on any attempt to
    subclass one, and on any lookalike object handed to :func:`allocator.allocate`.
    """


class InsufficientLiveTrackError(AllocatorError):
    """The live track is too short (or too degenerate) for the statistic asked of it."""


class UndefinedStatisticError(AllocatorError):
    """A statistic is mathematically undefined for this input — e.g. a Sharpe
    ratio over a zero-variance return series. Callers decide what to do; this
    package never invents a number."""


class PolicyError(AllocatorError):
    """An allocation policy is internally inconsistent or out of bounds."""


class PreRegistrationError(AllocatorError):
    """A regime tilt table without a pre-registration reference was applied.

    SPEC §11: "tilt table written in RULES.md before going live". A tilt with
    no reference to that pre-registration is exactly the free parameter the
    whole project exists to refuse.
    """


class SolverError(AllocatorError):
    """A convex program did not solve to optimality."""


class ConvergenceError(AllocatorError):
    """An iterative solver hit its iteration cap without converging."""
