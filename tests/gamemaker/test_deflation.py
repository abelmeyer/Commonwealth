"""DSR against synthetic cases with known answers (SPEC §8.3, §18 Phase 4).

The acceptance criteria this file enforces:
* a pure-noise strategy deflates to ~0 DSR once N is honest;
* the best-of-N noise strategy looks spectacular UNdeflated and fails
  deflated — the deflation, not the data, does the work;
* a genuine edge survives deflation;
* the SR* threshold matches the SPEC §8 formula, cross-checked against an
  independent Φ⁻¹ (bisection over math.erf, not statistics.NormalDist);
* N comes from cornucopia.trials.TrialRegistry.trial_count, never counted
  here (D-003) — proven against the real registry over a fake MLflow client.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from cornucopia.trials import TrialRegistry, TrialsConfig
from gamemaker.deflation import (
    EULER_GAMMA,
    PASS_BAR,
    STRONG_BAR,
    _verdict,
    deflated_sharpe_from_registry,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
)


def phi(z: float) -> float:
    """Standard normal CDF from math.erf — independent of NormalDist."""
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def phi_inv(p: float) -> float:
    """Bisection inverse of ``phi`` — an oracle for NormalDist.inv_cdf."""
    lo, hi = -10.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if phi(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# -- Sharpe ratio -------------------------------------------------------------

def test_sharpe_known_answer():
    # mean 0.02, sample std (ddof=1) sqrt(2)*0.01 -> SR = sqrt(2)
    assert sharpe_ratio([0.01, 0.03]) == pytest.approx(math.sqrt(2))


def test_sharpe_rejects_degenerate_inputs():
    with pytest.raises(ValueError):
        sharpe_ratio([0.01])
    with pytest.raises(ValueError):
        sharpe_ratio([0.01, 0.01, 0.01])
    with pytest.raises(ValueError):
        sharpe_ratio([0.01, np.nan])


# -- SR* threshold ------------------------------------------------------------

def test_expected_max_sharpe_matches_spec_formula_against_erf_oracle():
    n, var = 100, 0.01
    expected = math.sqrt(var) * (
        (1 - EULER_GAMMA) * phi_inv(1 - 1 / n)
        + EULER_GAMMA * phi_inv(1 - 1 / (n * math.e))
    )
    assert expected_max_sharpe(n, var) == pytest.approx(expected, abs=1e-9)
    # Regression pin of the same number.
    assert expected_max_sharpe(n, var) == pytest.approx(0.2530602893, abs=1e-9)


def test_expected_max_sharpe_monotone_in_n_and_scales_with_sr_std():
    v = 0.01
    assert 0 < expected_max_sharpe(10, v) < expected_max_sharpe(100, v) < expected_max_sharpe(10_000, v)
    assert expected_max_sharpe(50, 4 * v) == pytest.approx(2 * expected_max_sharpe(50, v))


def test_expected_max_sharpe_degenerate_cases():
    assert expected_max_sharpe(1, 0.5) == 0.0  # single trial: no selection effect
    assert expected_max_sharpe(100, 0.0) == 0.0  # all trials identical
    with pytest.raises(ValueError):
        expected_max_sharpe(0, 0.1)
    with pytest.raises(ValueError):
        expected_max_sharpe(10, -0.1)


# -- PSR / DSR closed-form cases ---------------------------------------------

def test_zero_mean_returns_give_dsr_exactly_half():
    # Exactly zero-mean returns: SR = 0, SR* = 0 (N=1) -> DSR = phi(0) = 0.5.
    returns = [0.01, -0.01, 0.02, -0.02, 0.005, -0.005]
    result = deflated_sharpe_ratio(returns, n_trials=1, sr_variance=0.0)
    assert result.dsr == pytest.approx(0.5)
    assert result.sharpe == pytest.approx(0.0)
    assert result.verdict == "fail"


def test_symmetric_two_point_returns_match_hand_derivation():
    # r alternates {0.02 x4, -0.01 x4}: mean 0.005, centered values ±0.015
    # exactly, so skew=0 and raw kurtosis=1 — the SPEC §8 denominator
    # sqrt(1 - γ₃SR + (γ₄-1)/4·SR²) collapses to exactly 1. With T=8,
    # SR = (1/3)·sqrt(7/8) and DSR = Φ(SR·sqrt(7)) = Φ(7/(6√2)), all by hand.
    returns = [0.02, -0.01, 0.02, -0.01, 0.02, -0.01, 0.02, -0.01]
    result = deflated_sharpe_ratio(returns, n_trials=1, sr_variance=0.0)
    assert result.skew == pytest.approx(0.0, abs=1e-12)
    assert result.kurtosis == pytest.approx(1.0)
    assert result.sharpe == pytest.approx((1 / 3) * math.sqrt(7 / 8))
    assert result.dsr == pytest.approx(phi(7 / (6 * math.sqrt(2))), abs=1e-12)


def test_asymmetric_series_regression_pin():
    # Cross-checked at build time against a step-by-step evaluation of the
    # SPEC §8 formula; pinned so any drift in moments/SR conventions is loud.
    crafted = [0.01, -0.005, 0.02, 0.0, -0.01, 0.015, 0.005, -0.002]
    result = deflated_sharpe_ratio(crafted, n_trials=5, sr_variance=0.02)
    assert result.sharpe == pytest.approx(0.4004193914, abs=1e-9)
    assert result.dsr == pytest.approx(0.7360592445, abs=1e-9)
    assert result.verdict == "fail"


# -- the Phase 4 acceptance cases --------------------------------------------

def test_pure_noise_deflates_to_approximately_zero():
    # A mediocre (median) noise strategy judged against an honest family
    # trial count: DSR collapses to ~0 (SPEC §18 Phase 4 acceptance).
    rng = np.random.default_rng(7)
    noise = rng.normal(0.0, 0.01, size=(500, 200))
    srs = np.array([sharpe_ratio(noise[:, j]) for j in range(200)])
    sr_var = float(np.var(srs, ddof=1))
    median_strategy = int(np.argsort(srs)[100])
    result = deflated_sharpe_ratio(noise[:, median_strategy], n_trials=200, sr_variance=sr_var)
    assert result.dsr < 0.01


def test_best_of_n_noise_shines_undeflated_and_fails_deflated():
    rng = np.random.default_rng(7)
    noise = rng.normal(0.0, 0.01, size=(500, 200))
    srs = np.array([sharpe_ratio(noise[:, j]) for j in range(200)])
    best = int(np.argmax(srs))
    sr_var = float(np.var(srs, ddof=1))
    # Undeflated (benchmark 0): the winner's-curse mirage.
    assert probabilistic_sharpe_ratio(noise[:, best], 0.0) > 0.99
    # Deflated with the honest N: below the RULES §2 pass bar.
    result = deflated_sharpe_ratio(noise[:, best], n_trials=200, sr_variance=sr_var)
    assert result.dsr < PASS_BAR
    assert result.verdict == "fail"


def test_genuine_edge_survives_deflation():
    rng = np.random.default_rng(11)
    edge = rng.normal(0.002, 0.01, size=2000)
    result = deflated_sharpe_ratio(edge, n_trials=200, sr_variance=0.0023)
    assert result.dsr >= STRONG_BAR
    assert result.verdict == "strong"


# -- verdict bands (SPEC §8: >=0.95 strong, 0.80–0.95 conditional, <0.80 fail)

def test_verdict_band_boundaries():
    assert _verdict(0.95) == "strong"
    assert _verdict(0.9499) == "conditional"
    assert _verdict(0.80) == "conditional"
    assert _verdict(0.7999) == "fail"


# -- N comes from the trial counter (D-003) -----------------------------------

class _Page(list):
    token = None


class _FakeMlflowClient:
    """Just enough of MlflowClient for TrialRegistry: experiments, runs, search."""

    def __init__(self):
        self._experiments = {}
        self._runs = []
        self._counter = 0

    def get_experiment_by_name(self, name):
        return self._experiments.get(name)

    def create_experiment(self, name):
        self._experiments[name] = SimpleNamespace(experiment_id="exp0", name=name)
        return "exp0"

    def create_run(self, experiment_id, tags=None, run_name=None):
        run = SimpleNamespace(
            info=SimpleNamespace(run_id=f"run{self._counter}"),
            data=SimpleNamespace(tags=dict(tags or {})),
        )
        self._counter += 1
        self._runs.append(run)
        return run

    def log_param(self, run_id, key, value):
        pass

    def log_metric(self, run_id, key, value):
        pass

    def set_terminated(self, run_id):
        pass

    def search_runs(self, experiment_ids, run_view_type=None, max_results=None, page_token=None):
        return _Page(self._runs)


def _registry_with_trials() -> TrialRegistry:
    registry = TrialRegistry(config=TrialsConfig(), client=_FakeMlflowClient())
    for i in range(4):
        registry.register_trial(
            tribute_id=f"mom-{i}", family="momentum", district="D1", kind="backtest",
            git_sha="abc1234", data_start="2026-01-01", data_end="2026-03-01",
        )
    for i in range(3):
        registry.register_trial(
            tribute_id=f"carry-{i}", family="carry", district="D3", kind="sweep_cell",
            git_sha="abc1234", data_start="2026-01-01", data_end="2026-03-01",
        )
    return registry


def test_registry_supplies_n_scoped_by_family_and_district():
    registry = _registry_with_trials()
    rng = np.random.default_rng(3)
    returns = rng.normal(0.001, 0.01, size=300)
    scoped = deflated_sharpe_from_registry(
        returns, registry, sr_variance=0.01, family="momentum", district="D1"
    )
    assert scoped.n_trials == 4
    assert scoped == deflated_sharpe_ratio(returns, n_trials=4, sr_variance=0.01)
    global_scope = deflated_sharpe_from_registry(returns, registry, sr_variance=0.01)
    assert global_scope.n_trials == 7
    # More trials on the counter -> a strictly higher bar.
    assert global_scope.sr_star > scoped.sr_star
    assert global_scope.dsr < scoped.dsr


def test_registry_with_zero_trials_refuses_judgment():
    registry = TrialRegistry(config=TrialsConfig(), client=_FakeMlflowClient())
    with pytest.raises(ValueError, match="D-003"):
        deflated_sharpe_from_registry([0.01, -0.01, 0.02], registry, sr_variance=0.01)


def test_no_deflation_is_announced(caplog):
    """D-057: SR*=0 is the EASIER bar, so it must never pass silently.

    N=1 at judgment time is far more likely to mean a sweep's cells never
    reached the trial counter than to mean an honestly unselected strategy.
    """
    import logging
    from gamemaker.deflation import expected_max_sharpe
    with caplog.at_level(logging.WARNING, logger="gamemaker.deflation"):
        assert expected_max_sharpe(1, 0.25) == 0.0
    assert "no deflation" in caplog.text
    assert "trial counter" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="gamemaker.deflation"):
        assert expected_max_sharpe(200, 0.0) == 0.0
    assert "no deflation" in caplog.text, "zero SR variance is the same soft pass"


def test_normal_deflation_stays_quiet(caplog):
    import logging
    from gamemaker.deflation import expected_max_sharpe
    with caplog.at_level(logging.WARNING, logger="gamemaker.deflation"):
        assert expected_max_sharpe(200, 0.25) > 0
    assert caplog.text == "", "a real deflation is not a warning"
