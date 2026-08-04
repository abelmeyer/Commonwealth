"""The Gamemakers — statistical validation gauntlet (SPEC §8, RULES §2).

Implements the four quantitative Gamemaker statistics from AFML ourselves
(D-010: mlfinlab went commercial; the math is ~200 lines each; interviews
test the math, not the import):

* Purged K-fold CV with embargo   — :mod:`gamemaker.purged_cv` (AFML ch.7)
* Deflated Sharpe Ratio           — :mod:`gamemaker.deflation` (Bailey & López de Prado)
* PBO via CSCV                    — :mod:`gamemaker.pbo` (AFML ch.11)
* Parameter-plateau check         — :mod:`gamemaker.plateau` (RULES §2, SPEC §8.6)

The multiple-testing denominator N is never computed here: it is read from
the MLflow trial counter via ``cornucopia.trials.TrialRegistry.trial_count``
(D-003 — the correction is infrastructure, not an honor system).

Everything operates on returns/statistics the caller supplies; this package
never loads market data and has zero write access to orders, allocations, or
risk config (CLAUDE.md invariants).
"""
from gamemaker.deflation import (
    DsrResult,
    deflated_sharpe_ratio,
    deflated_sharpe_from_registry,
    expected_max_sharpe,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
)
from gamemaker.pbo import PboResult, probability_of_backtest_overfitting
from gamemaker.plateau import PlateauResult, perturbation_grid, plateau_check
from gamemaker.purged_cv import PurgedKFold, label_horizon

__all__ = [
    "DsrResult",
    "PboResult",
    "PlateauResult",
    "PurgedKFold",
    "deflated_sharpe_ratio",
    "deflated_sharpe_from_registry",
    "expected_max_sharpe",
    "label_horizon",
    "perturbation_grid",
    "plateau_check",
    "probabilistic_sharpe_ratio",
    "probability_of_backtest_overfitting",
    "sharpe_ratio",
]
