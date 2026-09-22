"""gamemaker.family_wise against synthetic sweeps of known character.

D-133/C20: this module is a report-only second multiplicity correction beside
DSR/PBO, so the acceptance bar here is the same shape as
``tests/gamemaker/test_gauntlet.py``'s: pure noise must not look like a
finding, a real edge must be findable, and — the property that matters most
for a report-only module bolted onto a binding one — it must never be able to
change what the gauntlet itself says. ``arch`` is optional
(``requirements-familywise.txt``, D-088's pattern): every case that needs it
opens with ``pytest.importorskip("arch")`` so the suite skips cleanly in CI
and the worker runs it by hand, per the PR body.
"""
from __future__ import annotations

import builtins

import numpy as np
import pytest

from gamemaker.family_wise import family_wise_report, render
from gamemaker.gauntlet import GauntletConfig, SweepOutput, run_gauntlet

arch = pytest.importorskip("arch", reason="arch is optional — requirements-familywise.txt (D-088)")


def _grid(n: int) -> list[dict]:
    return [{"p": float(i)} for i in range(1, n + 1)]


def _noise_sweep(seed: int, t_rows: int = 400, n_configs: int = 50, sigma: float = 0.02) -> SweepOutput:
    rng = np.random.default_rng(seed)
    matrix = rng.normal(0.0, sigma, size=(t_rows, n_configs))
    return SweepOutput(
        returns_matrix=matrix,
        param_grid=_grid(n_configs),
        selected_index=0,
        n_trials=n_configs,
        tribute_id="noise-sweep",
    )


def _planted_sweep(
    seed: int,
    planted_index: int = 17,
    t_rows: int = 400,
    n_configs: int = 50,
    sigma: float = 0.02,
    edge_in_sigma_over_sqrt_t: float = 8.0,
) -> SweepOutput:
    rng = np.random.default_rng(seed)
    matrix = rng.normal(0.0, sigma, size=(t_rows, n_configs))
    matrix[:, planted_index] += edge_in_sigma_over_sqrt_t * sigma / np.sqrt(t_rows)
    return SweepOutput(
        returns_matrix=matrix,
        param_grid=_grid(n_configs),
        selected_index=planted_index,
        n_trials=n_configs,
        tribute_id="planted-sweep",
    )


# --- (a) pure noise: high p-values, MCS keeps most of the grid -------------


def test_pure_noise_reports_high_pvalues_and_broad_mcs():
    sweep = _noise_sweep(seed=42)
    result = family_wise_report(sweep, n_bootstrap=200, seed=7)

    assert result.available
    assert result.reality_check_pvalue > 0.10
    assert result.spa_pvalue_lower > 0.10
    assert result.spa_pvalue_consistent > 0.10
    assert result.spa_pvalue_upper > 0.10
    # "contains most cells": more than half of 50 survive at the 95% MCS.
    assert len(result.mcs_95) > 25

    block = render(result)
    assert "not a gate" in block
    assert "NOT AVAILABLE" not in block


# --- (b) one planted winner: SPA rejects, MCS narrows onto it --------------


def test_planted_edge_is_found_by_spa_and_mcs():
    planted_index = 17
    sweep = _planted_sweep(seed=42, planted_index=planted_index)
    result = family_wise_report(sweep, n_bootstrap=200, seed=7)

    assert result.available
    assert result.spa_pvalue_consistent < 0.05
    assert planted_index in result.mcs_95
    # The known planted winner narrows the 95% set well below the full grid.
    assert len(result.mcs_95) < 50


# --- (c) arch absent: an honest render, never an exception ------------------


def test_unavailable_when_arch_is_not_importable(monkeypatch):
    sweep = _noise_sweep(seed=1, t_rows=50, n_configs=5)
    real_import = builtins.__import__

    def _blocked_import(name, *args, **kwargs):
        if name == "arch" or name.startswith("arch."):
            raise ImportError("simulated: arch is not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)

    result = family_wise_report(sweep)

    assert result.available is False
    assert "arch" in result.reason
    assert result.reality_check_pvalue is None
    assert result.mcs_95 is None

    block = render(result)
    assert "NOT AVAILABLE" in block
    assert "arch" in block


def test_degenerate_columns_report_rather_than_crash():
    """A sweep where every column but one is a flat (zero-variance) return.

    ``gamemaker.gauntlet.SweepOutput`` refuses NaN/inf and fewer than 2
    columns at construction, so this is the realistic way a sweep ends up
    with effectively one usable configuration: the rest degenerate to zero
    variance (a strategy that never traded), which is exactly what
    ``column_sharpes`` reports as an undefined Sharpe. The module must report
    that, not raise.
    """
    t_rows, n_configs = 60, 5
    matrix = np.zeros((t_rows, n_configs))
    matrix[:, 0] = np.random.default_rng(3).normal(0.0, 0.01, size=t_rows)
    sweep = SweepOutput(
        returns_matrix=matrix,
        param_grid=_grid(n_configs),
        selected_index=0,
        n_trials=n_configs,
        tribute_id="degenerate-sweep",
    )

    result = family_wise_report(sweep, n_bootstrap=50, seed=1)

    assert result.available is False
    assert result.n_degenerate_configs == n_configs - 1
    assert render(result)  # renders without raising


# --- (d) the gauntlet's own verdict is untouched -----------------------------


def test_run_gauntlet_verdict_identical_with_and_without_the_harness():
    """The central claim: this module can be imported and called and the
    gauntlet's own verdict does not change by one byte.

    Two independent sweeps (same construction, fresh arrays) go through
    ``run_gauntlet`` before and after ``family_wise_report`` runs on a third
    copy of the same data. If the harness ever mutated shared state, read
    from the sweep in a way that had a side effect, or changed any gauntlet
    default, the two JSON dumps below would diverge.
    """
    config = GauntletConfig(n_partitions=8)  # small partition count keeps this test fast

    def fresh_sweep() -> SweepOutput:
        rng = np.random.default_rng(123)
        matrix = rng.normal(0.001, 0.02, size=(120, 6))
        return SweepOutput(
            returns_matrix=matrix,
            param_grid=_grid(6),
            selected_index=2,
            n_trials=6,
            tribute_id="verdict-stability",
        )

    verdict_before = run_gauntlet(fresh_sweep(), config).to_json()

    family_wise_report(fresh_sweep(), n_bootstrap=50, seed=0)

    verdict_after = run_gauntlet(fresh_sweep(), config).to_json()

    assert verdict_before == verdict_after
