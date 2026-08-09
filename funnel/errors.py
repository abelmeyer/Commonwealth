"""Funnel exceptions. A funnel that swallows a problem is a funnel that
graduates one, so every one of these is raised rather than returned.

Note what is NOT here: there is no exception for "the tribute failed". A
failing tribute is a normal, expected outcome and comes back as a
:class:`funnel.record.TributeRecord` with a §9 disposition on it. These
exceptions are for the cases where the funnel cannot honestly produce a
record at all.
"""
from __future__ import annotations


class FunnelError(Exception):
    """Base class for every funnel failure."""


class TrialCounterUnavailable(FunnelError):
    """The MLflow trial counter could not be read.

    CLAUDE.md is unconditional: "Every backtest, sweep cell, and revived
    tribute MUST log to MLflow. If MLflow is down, do not run experiments —
    fix MLflow first. The trial counter is sacred." A sweep run while the
    counter is unreachable produces results that N never saw, which silently
    lowers the DSR bar for every tribute afterwards. So the funnel refuses to
    start rather than degrade.
    """


class UncountedTrialsError(FunnelError):
    """A sweep produced results the trial counter did not account for.

    Raised when the number of registered trials does not match the number of
    planned cells. The sweep harness pre-registers every cell before the
    first one runs, so this should be unreachable — it is checked anyway,
    because the failure it guards against is invisible in the output.
    """


class HoldoutReachError(FunnelError):
    """Something tried to put the locked holdout inside the funnel.

    RULES §1: the holdout must never be loaded, plotted, summarized or
    referenced before a tribute's single final judgment run. The funnel has
    no input for it and no code path to it; this exception exists so that an
    attempt to bolt one on fails loudly at the boundary instead of quietly
    becoming a field on a record.
    """


class DispositionError(FunnelError):
    """A §9 destination could not be constructed for a decided outcome.

    Almost always a missing revival predicate: SPEC §7 requires a
    Cryochamber record to carry machine-checkable revival predicates, and
    the funnel will not freeze a tribute with no stated thaw condition (see
    :class:`funnel.disposition.CryoPolicy`).
    """
