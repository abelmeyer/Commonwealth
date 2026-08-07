"""Parameter-sweep harness (SPEC §6, Track J): every cell is a trial.

Owned exclusively by the ``sweep/`` package and ``tests/sweep/`` (see
CLAUDE.md worker-session boundaries). This package IMPORTS ``arena``,
``costs`` and ``cornucopia.trials``; it never reimplements or edits them.

The one number this package protects is N — the MLflow trial count that
deflates every future Sharpe ratio (RULES §2, SPEC §8). The design rule that
follows: **a cell may not execute until every planned cell is registered as a
trial** (``sweep.harness``), so no result can ever exist that the counter did
not see. Failed, aborted and abandoned cells are trials too (RULES §7).

Public surface::

    from sweep import ParameterGrid          # the declared, immutable grid
    from sweep import SweepHarness           # pre-register all cells, then run
    from sweep import SweepResult, CellResult
    from sweep import arena_cost_model       # real costs.cost -> arena CostModel
"""
from sweep.adapter import arena_cost_model
from sweep.grid import ParameterGrid
from sweep.harness import SweepHarness
from sweep.results import (
    STATUS_ABANDONED,
    STATUS_FAILED,
    STATUS_FINISHED,
    CellResult,
    SweepResult,
)

__all__ = [
    "ParameterGrid",
    "SweepHarness",
    "SweepResult",
    "CellResult",
    "arena_cost_model",
    "STATUS_FINISHED",
    "STATUS_FAILED",
    "STATUS_ABANDONED",
]
