"""The gauntlet end-to-end, against synthetic sweeps of known character.

Two acceptance cases anchor everything else:

* **A genuine edge passes.** A sweep whose configurations share a real mean
  return, best at the centre of the grid and degrading smoothly away from it,
  clears all five gates.
* **Pure noise cannot pass.** A sweep of zero-mean columns, judged at the
  column that happened to win — the winner's curse, which is exactly what a
  parameter sweep manufactures — fails. ``test_track_d_noise_reproduction``
  pins the Track D numbers end-to-end (undeflated PSR 0.9996 -> deflated DSR
  0.67 -> FAIL), and ``test_noise_never_passes_over_many_seeds`` shows it is
  the construction and not the seed: 60 independent noise sweeps, zero passes.

Everything is synthetic; nothing here touches market data, and — the hard
boundary this module exists inside — nothing here touches the locked holdout.
"""
from __future__ import annotations

import json
from collections import Counter

import numpy as np
import pandas as pd
import pytest

from gamemaker.gauntlet import (
    GauntletConfig,
    RefitContractError,
    RegimePolicy,
    SweepOutput,
    column_sharpes,
    gate_plateau,
    gate_regimes,
    neighborhood,
    run_gauntlet,
)
from gamemaker.plateau import perturbation_grid
from gamemaker.verdict import (
    HOLDOUT_NOT_RUN,
    OUT_OF_SCOPE_CONDITIONS,
    GateStatus,
    Verdict,
    worst,
)

GOOD_PARAMS = {"lookback": 20.0, "threshold": 2.0}
FAST = GauntletConfig(n_partitions=8)  # C(8,4)=70 CSCV combinations, not 12870


# -- synthetic sweeps ---------------------------------------------------------


def label_times(n_rows: int, horizon: int = 5) -> pd.Series:
    """Every observation labelled by what happens over the next ``horizon`` bars."""
    idx = np.arange(n_rows)
    return pd.Series(np.minimum(idx + horizon, n_rows - 1), index=idx)


def regime_labels(n_rows: int, n_regimes: int = 4) -> list:
    """Contiguous equal-length regimes, in the shape the Observatory emits."""
    return [f"R{i * n_regimes // n_rows}" for i in range(n_rows)]


def good_sweep(seed: int = 11, n_rows: int = 3000, base_mu: float = 0.10, **kw):
    """A sweep with a real, broad edge: the acceptance case that must PASS.

    Configuration j earns ``base_mu * (1 - 0.15 * d_j)`` per period, where
    ``d_j`` is its normalized distance from the selected cell — a ridge, not a
    spike. Columns share a common noise factor (neighbouring parameters of one
    strategy produce highly correlated returns) plus a small idiosyncratic
    part. The common factor is centred so the fixture's edge is exactly the
    designed one: the point of the test is the pipeline's arithmetic, not
    whether one draw of market noise happened to be kind. The per-column
    idiosyncratic noise stays random, so the Sharpe estimates still carry
    sampling error.
    """
    decay = kw.get("decay", 0.15)
    idio = kw.get("idio", 0.10)
    common = kw.get("common", 0.98)
    grid = perturbation_grid(GOOD_PARAMS, n_steps=5)
    selected = next(
        i
        for i, cell in enumerate(grid)
        if all(abs(cell[k] - v) < 1e-12 for k, v in GOOD_PARAMS.items())
    )
    axes = {k: sorted({cell[k] for cell in grid}) for k in GOOD_PARAMS}
    distance = np.array(
        [
            np.hypot(*[(axes[k].index(cell[k]) - 2) / 2 for k in GOOD_PARAMS]) / np.sqrt(2)
            for cell in grid
        ]
    )
    mu = base_mu * (1 - decay * distance)
    rng = np.random.default_rng(seed)
    factor = rng.normal(0.0, common, size=(n_rows, 1))
    factor -= factor.mean()
    matrix = mu + factor + rng.normal(0.0, idio, size=(n_rows, len(grid)))
    return matrix, grid, selected


def noise_sweep(seed: int = 7, n_rows: int = 500, axes=(20, 10)):
    """A sweep of pure noise, judged at the column that won in sample.

    Zero mean everywhere: there is nothing to find. The selected column is the
    argmax of in-sample Sharpe, which is precisely the selection a parameter
    sweep performs and precisely the mirage the DSR exists to deflate.
    """
    n_configs = axes[0] * axes[1]
    rng = np.random.default_rng(seed)
    matrix = rng.normal(0.0, 0.01, size=(n_rows, n_configs))
    grid = [
        {"lookback": float(x), "threshold": float(y)}
        for x in np.linspace(4.0, 40.0, axes[0])
        for y in np.linspace(0.5, 5.0, axes[1])
    ]
    return matrix, grid, int(np.argmax(column_sharpes(matrix)))


def build(matrix, grid, selected, **kw) -> SweepOutput:
    n_rows = matrix.shape[0]
    kw.setdefault("n_trials", 500)
    kw.setdefault("label_times", label_times(n_rows))
    kw.setdefault("regime_labels", regime_labels(n_rows))
    return SweepOutput(
        returns_matrix=matrix, param_grid=grid, selected_index=selected, **kw
    )


def refit_from(matrix, selected):
    """A refit that reproduces the selected column on each test fold."""
    return lambda train_idx, test_idx: matrix[test_idx, selected]


# =============================================================================
# The two acceptance cases
# =============================================================================


def test_genuine_edge_passes_every_gate():
    matrix, grid, selected = good_sweep()
    sweep = build(matrix, grid, selected, tribute_id="good-edge")
    verdict = run_gauntlet(sweep, FAST, refit_fold=refit_from(matrix, selected))

    assert verdict.status is GateStatus.PASS
    assert [g.status for g in verdict.gates] == [GateStatus.PASS] * 5
    assert verdict.failed_gates == ()
    assert verdict.unproven_gates == ()
    assert verdict.gate("dsr").value >= 0.95
    assert verdict.gate("pbo").value < 0.20
    assert "continues to SPEC §8 step 7" in verdict.disposition


def test_genuine_edge_passes_across_seeds():
    """The edge is the fixture's character, not one lucky draw."""
    statuses = Counter()
    for seed in range(15):
        matrix, grid, selected = good_sweep(seed=seed)
        sweep = build(matrix, grid, selected, tribute_id=f"good-{seed}")
        statuses[run_gauntlet(sweep, FAST, refit_fold=refit_from(matrix, selected)).status] += 1
    assert statuses == Counter({GateStatus.PASS: 15})


def test_track_d_noise_reproduction():
    """Track D end-to-end: PSR 0.9996 undeflated, DSR 0.67 deflated, FAIL.

    Same construction as ``tests/gamemaker/test_deflation.py`` (500 x 200
    zero-mean columns, seed 7, best-of-N selection), now driven through the
    whole pipeline rather than the statistic alone.
    """
    matrix, grid, selected = noise_sweep()
    sweep = build(matrix, grid, selected, tribute_id="pure-noise", n_trials=200)
    verdict = run_gauntlet(sweep, refit_fold=refit_from(matrix, selected))

    dsr = verdict.gate("dsr")
    assert dsr.detail["undeflated_psr_vs_zero"] == pytest.approx(0.9996, abs=5e-5)
    assert dsr.value == pytest.approx(0.6681, abs=5e-4)
    assert dsr.status is GateStatus.FAIL

    # The mirage and its correction both survive into the audit record.
    assert "0.9996" in dsr.reason
    assert "DSR 0.6681" in dsr.comparison
    assert "0.80" in dsr.comparison

    # And the spike the sweep found fails the plateau independently.
    assert verdict.gate("plateau").status is GateStatus.FAIL
    assert verdict.status is GateStatus.FAIL


def test_noise_never_passes_over_many_seeds():
    """60 independent noise sweeps, best-of-64 selection each: zero passes.

    This is the load-bearing claim of the whole gauntlet, so it is asserted
    over seeds rather than at one of them. Recorded alongside it: no single
    gate carries the result — the DSR alone lets an occasional draw through at
    CONDITIONAL, and the conjunction is what closes the door.
    """
    overall = Counter()
    per_gate = {g: Counter() for g in ("purged_cv", "dsr", "pbo", "regimes", "plateau")}
    for seed in range(60):
        matrix, grid, selected = noise_sweep(seed=1000 + seed, n_rows=400, axes=(8, 8))
        sweep = build(
            matrix, grid, selected, tribute_id=f"noise-{seed}", n_trials=64,
            label_times=label_times(400), regime_labels=regime_labels(400),
        )
        verdict = run_gauntlet(sweep, FAST, refit_fold=refit_from(matrix, selected))
        overall[verdict.status] += 1
        for name in per_gate:
            per_gate[name][verdict.gate(name).status] += 1

    assert overall[GateStatus.PASS] == 0, f"noise passed the gauntlet: {overall}"
    assert overall[GateStatus.FAIL] >= 55  # the rest are NOT_RUN, also not a pass
    # No single gate is doing all the work, and the DSR is not infallible alone.
    assert per_gate["dsr"][GateStatus.PASS] == 0
    assert per_gate["plateau"][GateStatus.PASS] == 0
    assert per_gate["pbo"][GateStatus.PASS] == 0


def test_noise_that_slips_one_gate_is_still_not_alive():
    """The one draw in 60 whose DSR nearly convinced: the conjunction holds it.

    Seed 1031 deflates to 0.8935 — inside RULES §2's conditional band, above
    the 0.80 bar. No gate is a sole arbiter, and this is why: PBO is
    conditional and the plateau cannot even be evaluated at the grid edge the
    winner sat on, so the verdict is unproven rather than a pass.
    """
    matrix, grid, selected = noise_sweep(seed=1031, n_rows=400, axes=(8, 8))
    sweep = build(
        matrix, grid, selected, tribute_id="lucky-noise", n_trials=64,
        label_times=label_times(400), regime_labels=regime_labels(400),
    )
    verdict = run_gauntlet(sweep, FAST, refit_fold=refit_from(matrix, selected))
    assert verdict.gate("dsr").status is GateStatus.CONDITIONAL
    assert verdict.gate("dsr").value == pytest.approx(0.8935, abs=5e-4)
    assert verdict.status is not GateStatus.PASS
    assert len(verdict.unproven_gates) >= 2


# =============================================================================
# Boundary 1 — the locked holdout is never touched (RULES §1, SPEC §8 step 8)
# =============================================================================


def test_every_verdict_reports_the_holdout_as_not_run():
    for builder in (good_sweep, noise_sweep):
        matrix, grid, selected = builder()
        verdict = run_gauntlet(build(matrix, grid, selected), FAST)
        assert verdict.holdout_status == HOLDOUT_NOT_RUN
        assert "not run" in verdict.holdout_status
        assert "RULES §1" in verdict.holdout_status
        assert verdict.to_dict()["holdout"] == HOLDOUT_NOT_RUN
        assert "step 8" in verdict.render()


def test_holdout_status_cannot_be_overwritten():
    """A passing tribute is exactly when someone would want to peek."""
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected), FAST)
    with pytest.raises(ValueError, match="never reads the locked holdout"):
        Verdict(
            tribute_id="peeker",
            gates=verdict.gates,
            n_trials=500,
            holdout_status="holdout Sharpe 1.4, consistent with in-sample",
        )


def test_the_sweep_input_has_no_holdout_channel():
    """There is no field through which holdout data could reach the gauntlet."""
    fields = set(SweepOutput.__dataclass_fields__)
    assert not any("holdout" in f for f in fields)
    with pytest.raises(TypeError):
        SweepOutput(
            returns_matrix=np.ones((10, 2)),
            param_grid=[{"a": 1.0}] * 2,
            selected_index=0,
            n_trials=5,
            holdout_returns=np.ones(10),
        )


def test_verdict_never_claims_graduation():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(
        build(matrix, grid, selected), FAST, refit_fold=refit_from(matrix, selected)
    )
    assert verdict.status is GateStatus.PASS
    assert not hasattr(verdict, "alive")
    assert verdict.graduation_blocked_by == OUT_OF_SCOPE_CONDITIONS
    blockers = " ".join(verdict.graduation_blocked_by)
    assert "step 1" in blockers and "step 7" in blockers and "step 8" in blockers
    assert "cost model" in blockers


# =============================================================================
# Boundary 2 — thresholds are RULES §2 as written, and cited on every gate
# =============================================================================


def test_every_gate_cites_its_binding_rule_and_its_number():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(
        build(matrix, grid, selected), FAST, refit_fold=refit_from(matrix, selected)
    )
    steps = {g.gate: g.spec_step for g in verdict.gates}
    assert steps == {"purged_cv": 2, "dsr": 3, "pbo": 4, "regimes": 5, "plateau": 6}
    for gate in verdict.gates:
        assert gate.threshold.rule
        assert gate.threshold.source in {"RULES §2", "SPEC §8 step 2"}
        assert gate.comparison
        assert gate.detail


def test_the_quoted_thresholds_are_the_rules_text():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected), FAST)
    assert verdict.gate("dsr").threshold.rule == (
        "DSR >= 0.80 with N = full MLflow trial count for its family+district "
        "scope (>=0.95 = strong)"
    )
    assert verdict.gate("pbo").threshold.rule == "PBO < 0.20"
    assert verdict.gate("plateau").threshold.rule == (
        "parameter plateau (max Sharpe within 30% of neighborhood median under "
        "+/-50% perturbation)"
    )
    assert "Amendment 3" in verdict.gate("plateau").threshold.bands
    assert verdict.gate("regimes").threshold.rule == "no catastrophic single-regime failure"


def test_the_one_unregistered_threshold_is_flagged_as_such():
    """RULES §2's regime condition has no number; the pipeline says so, loudly."""
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected), FAST)
    pre_registered = {g.gate: g.threshold.pre_registered for g in verdict.gates}
    assert pre_registered == {
        "purged_cv": True, "dsr": True, "pbo": True, "regimes": False, "plateau": True,
    }
    regimes = verdict.gate("regimes")
    assert "NOT pre-registered" in regimes.threshold.operationalization
    assert regimes.detail["threshold_pre_registered"] is False
    assert "[threshold NOT pre-registered]" in verdict.render()
    assert verdict.to_dict()["metadata"]["regime_policy"]["pre_registered"] is False


@pytest.mark.parametrize(
    "n_trials, expected",
    [
        (2, GateStatus.PASS),  # barely deflated: strong
        (10_000_000_000, GateStatus.FAIL),  # an absurd N buries any edge
    ],
)
def test_dsr_band_follows_the_number(n_trials, expected):
    matrix, grid, selected = good_sweep()
    sweep = build(matrix, grid, selected, n_trials=n_trials, sr_variance=0.0025)
    verdict = run_gauntlet(sweep, FAST)
    gate = verdict.gate("dsr")
    assert gate.status is expected
    # The status is re-derivable from the recorded number and the bar alone.
    assert (gate.value >= 0.95) is (gate.status is GateStatus.PASS)
    assert (gate.value < 0.80) is (gate.status is GateStatus.FAIL)


def test_dsr_conditional_band_is_cryochamber_not_pass():
    """0.80 <= DSR < 0.95 is 'more data', never a pass (SPEC §8 step 3)."""
    matrix, grid, selected = good_sweep()
    # Tune V[SR] so the deflation lands the DSR inside the conditional band.
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        gate = run_gauntlet(
            build(matrix, grid, selected, sr_variance=mid), FAST
        ).gate("dsr")
        if gate.value > 0.90:
            lo = mid
        else:
            hi = mid
    gate = run_gauntlet(build(matrix, grid, selected, sr_variance=lo), FAST).gate("dsr")
    assert 0.80 <= gate.value < 0.95
    assert gate.status is GateStatus.CONDITIONAL
    assert "Cryochamber" in gate.threshold.bands


def test_pbo_bands():
    # A sweep with one genuinely dominant configuration: the in-sample winner
    # is the same one out of sample, so PBO collapses.
    matrix, grid, selected = good_sweep()
    assert run_gauntlet(build(matrix, grid, selected), FAST).gate("pbo").status is GateStatus.PASS

    # Pure noise: the in-sample winner is a coin flip out of sample, PBO ~ 0.5.
    matrix, grid, selected = noise_sweep(seed=3, n_rows=400, axes=(8, 8))
    gate = run_gauntlet(build(matrix, grid, selected, n_trials=64), FAST).gate("pbo")
    assert gate.value > 0.20
    assert gate.status in (GateStatus.CONDITIONAL, GateStatus.FAIL)
    assert (gate.value > 0.50) is (gate.status is GateStatus.FAIL)


def test_pbo_above_half_is_a_graveyard_disposition():
    """SPEC §9 names PBO > 0.5 as permanent death — the one §9 call made here."""
    verdicts = [
        run_gauntlet(
            build(*noise_sweep(seed=s, n_rows=400, axes=(8, 8)), n_trials=64), FAST
        )
        for s in range(12)
    ]
    graveyard = [v for v in verdicts if v.gate("pbo").value > 0.50]
    assert graveyard, "expected at least one noise sweep above the PBO fail bar"
    for verdict in graveyard:
        assert verdict.gate("pbo").status is GateStatus.FAIL
        assert verdict.disposition.startswith("graveyard")
        assert "SPEC §9" in verdict.disposition


def test_plateau_uses_amendment_3_and_names_it():
    """A neighborhood whose typical cell loses money is a spike by construction."""
    grid = perturbation_grid(GOOD_PARAMS, n_steps=3)
    rng = np.random.default_rng(0)
    matrix = rng.normal(-0.05, 1.0, size=(400, len(grid)))
    selected = next(
        i for i, c in enumerate(grid)
        if all(abs(c[k] - v) < 1e-12 for k, v in GOOD_PARAMS.items())
    )
    matrix[:, selected] = rng.normal(0.05, 1.0, size=400)  # one profitable spike
    gate = gate_plateau(build(matrix, grid, selected), FAST)
    assert gate.status is GateStatus.FAIL
    assert gate.detail["median_sharpe"] < 0
    assert "Amendment 3" in gate.reason
    assert "Amendment 3" in gate.threshold.bands


def test_plateau_without_full_coverage_cannot_claim_a_pass():
    """A grid that never reaches ±50% has not evaluated the registered surface."""
    grid = [{"lookback": v} for v in (18.0, 19.0, 20.0, 21.0, 22.0)]  # only ±10%
    rng = np.random.default_rng(4)
    matrix = rng.normal(0.05, 1.0, size=(2000, len(grid)))
    gate = gate_plateau(build(matrix, grid, 2), FAST)
    assert gate.detail["full_coverage"] is False
    assert gate.status is GateStatus.CONDITIONAL
    assert "does not reach ±50%" in gate.reason


def test_plateau_neighborhood_is_the_pm50_percent_subgrid():
    grid = [{"lookback": v} for v in (5.0, 9.0, 10.0, 15.0, 16.0, 30.0)]
    matrix = np.tile(np.linspace(0.1, 0.6, len(grid)), (100, 1)) + np.random.default_rng(
        1
    ).normal(0, 1, size=(100, len(grid)))
    indices, sharpes, coverage = neighborhood(build(matrix, grid, 2))
    assert [grid[i]["lookback"] for i in indices] == [5.0, 9.0, 10.0, 15.0]
    assert coverage == {"lookback": True}  # 5.0 == 10·0.5 and 15.0 == 10·1.5
    assert sharpes.size == 4


# =============================================================================
# Step 2 — purged CV: protocol, not a bar
# =============================================================================


def test_purged_cv_without_labels_cannot_run_and_dsr_falls_back_to_in_sample():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected, label_times=None), FAST)
    gate = verdict.gate("purged_cv")
    assert gate.status is GateStatus.NOT_RUN
    assert "no label_times" in gate.reason
    assert verdict.gate("dsr").detail["returns_source"].startswith("in-sample")
    # Every other gate passed, and it still is not a pass.
    assert verdict.status is GateStatus.NOT_RUN


def test_purged_cv_without_refit_is_conditional_not_pass():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected), FAST)
    gate = verdict.gate("purged_cv")
    assert gate.status is GateStatus.CONDITIONAL
    assert gate.detail["refit_supplied"] is False
    assert gate.detail["n_purged_total"] > 0
    assert "the cross-validation is not" in gate.reason
    assert verdict.status is GateStatus.CONDITIONAL


def test_purged_cv_with_refit_produces_the_series_the_dsr_judges():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(
        build(matrix, grid, selected), FAST, refit_fold=refit_from(matrix, selected)
    )
    gate = verdict.gate("purged_cv")
    assert gate.status is GateStatus.PASS
    assert gate.detail["n_oos_rows"] == matrix.shape[0]
    assert gate.detail["embargo_floor_met"] is True
    assert verdict.gate("dsr").detail["returns_source"].startswith("purged out-of-sample")


def test_purging_removes_training_rows_and_counts_them():
    matrix, grid, selected = good_sweep(n_rows=400)
    horizon = 20
    verdict = run_gauntlet(
        build(matrix, grid, selected, label_times=label_times(400, horizon=horizon)),
        FAST,
    )
    gate = verdict.gate("purged_cv")
    folds = gate.detail["folds"]
    assert len(folds) == 5
    assert all(f["n_purged"] > 0 for f in folds)
    assert gate.detail["n_purged_total"] == sum(f["n_purged"] for f in folds)
    assert str(horizon) in gate.detail["label_horizon"]


def test_an_embargo_below_the_floor_is_not_run_not_ignored():
    matrix, grid, selected = good_sweep(n_rows=400)
    config = GauntletConfig(n_partitions=8, embargo=1)  # label horizon is 5
    verdict = run_gauntlet(
        build(matrix, grid, selected, label_times=label_times(400, horizon=5)), config
    )
    gate = verdict.gate("purged_cv")
    assert gate.status is GateStatus.NOT_RUN
    assert "shorter than the label horizon" in gate.reason
    # The other four gates still produced their numbers (RULES §7).
    assert all(g.status is not GateStatus.NOT_RUN for g in verdict.gates if g.gate != "purged_cv")


def test_labels_that_swallow_the_sample_are_a_structural_fail():
    """If every training row leaks, the design cannot be cross-validated."""
    matrix, grid, selected = good_sweep(n_rows=200)
    everything = pd.Series(np.full(200, 199), index=np.arange(200))
    verdict = run_gauntlet(build(matrix, grid, selected, label_times=everything), FAST)
    gate = verdict.gate("purged_cv")
    assert gate.status is GateStatus.FAIL
    assert "0 training rows" in gate.comparison
    assert verdict.status is GateStatus.FAIL


def test_a_refit_callback_that_breaks_its_contract_raises():
    matrix, grid, selected = good_sweep(n_rows=200)
    sweep = build(matrix, grid, selected)
    with pytest.raises(RefitContractError, match="returned 3 returns"):
        run_gauntlet(sweep, FAST, refit_fold=lambda tr, te: np.zeros(3))
    with pytest.raises(RefitContractError, match="NaN/inf"):
        run_gauntlet(sweep, FAST, refit_fold=lambda tr, te: np.full(te.size, np.nan))


# =============================================================================
# Step 5 — regimes
# =============================================================================


def _regime_sweep(per_regime_mu, n_per=200, sigma=1.0, seed=5):
    """A two-config sweep whose selected column has a per-regime mean."""
    rng = np.random.default_rng(seed)
    chunks, labels = [], []
    for name, mu in per_regime_mu.items():
        chunks.append(rng.normal(mu, sigma, size=n_per))
        labels += [name] * n_per
    selected_col = np.concatenate(chunks)
    other = rng.normal(0.0, sigma, size=selected_col.size)
    matrix = np.column_stack([selected_col, other])
    grid = [{"lookback": 20.0}, {"lookback": 21.0}]
    return matrix, grid, labels


def test_a_catastrophic_regime_fails():
    matrix, grid, labels = _regime_sweep({"bull": 0.30, "deleveraging": -0.40, "chop": 0.05})
    gate = gate_regimes(build(matrix, grid, 0, regime_labels=labels), RegimePolicy())
    assert gate.status is GateStatus.FAIL
    assert "deleveraging" in gate.comparison
    assert gate.value <= -2.0
    assert "not a pre-registered number" in gate.reason


def test_single_regime_only_profits_are_conditional_not_victory():
    matrix, grid, labels = _regime_sweep({"bull": 0.40, "chop": -0.02, "stress": -0.01})
    gate = gate_regimes(build(matrix, grid, 0, regime_labels=labels), RegimePolicy())
    assert gate.status is GateStatus.CONDITIONAL
    assert "Cryochamber" in gate.reason
    assert gate.detail["n_regimes_judged"] == 3


def test_profits_in_every_regime_pass():
    matrix, grid, labels = _regime_sweep({"bull": 0.20, "chop": 0.15, "stress": 0.18})
    gate = gate_regimes(build(matrix, grid, 0, regime_labels=labels), RegimePolicy())
    assert gate.status is GateStatus.PASS
    assert all(r["judged"] for r in gate.detail["regimes"])


def test_regimes_are_attributed_to_the_out_of_sample_series_when_one_exists():
    """Step 5 judges what step 2 produced, aligned row-for-row."""
    matrix, grid, selected = good_sweep(n_rows=600)
    sweep = build(matrix, grid, selected, label_times=label_times(600),
                  regime_labels=regime_labels(600))

    with_refit = run_gauntlet(sweep, FAST, refit_fold=refit_from(matrix, selected))
    assert with_refit.gate("regimes").detail["returns_source"].startswith("purged out-of-sample")

    without = run_gauntlet(sweep, FAST)
    assert without.gate("regimes").detail["returns_source"].startswith("in-sample")

    # Same underlying returns either way, so the same regimes are judged.
    assert [r["regime"] for r in with_refit.gate("regimes").detail["regimes"]] == [
        r["regime"] for r in without.gate("regimes").detail["regimes"]
    ]


def test_regime_attribution_rejects_a_misaligned_series():
    matrix, grid, selected = good_sweep(n_rows=400)
    sweep = build(matrix, grid, selected, regime_labels=regime_labels(400))
    with pytest.raises(ValueError, match="needs them aligned"):
        gate_regimes(sweep, RegimePolicy(), returns=np.zeros(399))


def test_rows_no_fold_covered_are_left_out_of_the_regime_split():
    """NaN-padded out-of-sample rows are absent, not counted as zero returns."""
    matrix, grid, selected = good_sweep(n_rows=400)
    sweep = build(matrix, grid, selected, regime_labels=regime_labels(400))
    partial = np.full(400, np.nan)
    partial[:200] = matrix[:200, selected]
    gate = gate_regimes(sweep, RegimePolicy(), returns=partial)
    counts = {r["regime"]: r["n_obs"] for r in gate.detail["regimes"]}
    assert counts == {"R0": 100, "R1": 100, "R2": 0, "R3": 0}
    assert gate.detail["n_regimes_judged"] == 2


def test_regime_gate_needs_labels_and_enough_of_them():
    matrix, grid, selected = good_sweep(n_rows=400)
    gate = gate_regimes(build(matrix, grid, selected, regime_labels=None), RegimePolicy())
    assert gate.status is GateStatus.NOT_RUN
    assert "no regime_labels" in gate.reason

    thin = ["only-one"] * 390 + ["sliver"] * 10
    gate = gate_regimes(build(matrix, grid, selected, regime_labels=thin), RegimePolicy())
    assert gate.status is GateStatus.NOT_RUN
    assert gate.detail["n_regimes_judged"] == 1
    assert [r["regime"] for r in gate.detail["regimes"]] == ["only-one", "sliver"]


def test_the_catastrophic_floor_is_configurable_and_reported():
    # A regime that wobbles to t = -1.6: convicted at a -1.0 floor, acquitted
    # at the -2.0 default. Where the line sits is a choice, so it is reported.
    matrix, grid, labels = _regime_sweep({"bull": 0.30, "wobble": -0.07, "chop": 0.05})
    lenient = gate_regimes(build(matrix, grid, 0, regime_labels=labels), RegimePolicy())
    strict = gate_regimes(
        build(matrix, grid, 0, regime_labels=labels), RegimePolicy(catastrophic_t=-1.0)
    )
    assert lenient.status is not GateStatus.FAIL
    assert strict.status is GateStatus.FAIL
    assert strict.detail["catastrophic_t"] == -1.0
    assert lenient.detail["catastrophic_t"] == -2.0


def test_regime_policy_validation():
    with pytest.raises(ValueError, match="must be negative"):
        RegimePolicy(catastrophic_t=1.0)
    with pytest.raises(ValueError, match="min_obs"):
        RegimePolicy(min_obs=1)


# =============================================================================
# The trial count comes from the counter, never from here (D-003)
# =============================================================================


class FakeRegistry:
    def __init__(self, count):
        self.count = count
        self.calls = []

    def trial_count(self, family=None, district=None):
        self.calls.append((family, district))
        return self.count


def test_n_trials_is_read_from_the_registry_for_the_family_district_scope():
    matrix, grid, selected = good_sweep()
    registry = FakeRegistry(742)
    sweep = build(
        matrix, grid, selected, n_trials=None, registry=registry,
        family="momentum", district="D1",
    )
    verdict = run_gauntlet(sweep, FAST)
    assert verdict.n_trials == 742
    assert verdict.gate("dsr").detail["n_trials"] == 742
    assert registry.calls == [("momentum", "D1")]
    assert "N = 742 trials" in verdict.render()


def test_a_registry_that_has_not_seen_this_trial_is_an_error():
    matrix, grid, selected = good_sweep()
    sweep = build(matrix, grid, selected, n_trials=None, registry=FakeRegistry(0))
    with pytest.raises(ValueError, match="must itself be a registered trial"):
        run_gauntlet(sweep, FAST)


def test_sr_variance_is_estimated_from_the_sweep_when_not_supplied():
    matrix, grid, selected = noise_sweep()
    detail = run_gauntlet(build(matrix, grid, selected, n_trials=200)).gate("dsr").detail
    assert detail["sr_variance_source"].startswith("estimated")
    assert detail["sr_variance_n_configs"] == 200
    expected = float(np.var(column_sharpes(matrix), ddof=1))
    assert detail["sr_variance"] == pytest.approx(expected)


def test_a_larger_cross_trial_sr_variance_deflates_harder():
    matrix, grid, selected = good_sweep()
    mild = run_gauntlet(build(matrix, grid, selected, sr_variance=1e-6), FAST).gate("dsr")
    harsh = run_gauntlet(build(matrix, grid, selected, sr_variance=0.01), FAST).gate("dsr")
    assert harsh.detail["sr_star"] > mild.detail["sr_star"]
    assert harsh.value < mild.value
    assert harsh.detail["sr_variance_source"] == "caller-supplied"


# =============================================================================
# Aggregation, disposition, serialization
# =============================================================================


def test_the_worst_gate_decides_and_not_run_outranks_conditional():
    assert worst([GateStatus.PASS, GateStatus.PASS]) is GateStatus.PASS
    assert worst([GateStatus.PASS, GateStatus.CONDITIONAL]) is GateStatus.CONDITIONAL
    assert worst([GateStatus.CONDITIONAL, GateStatus.NOT_RUN]) is GateStatus.NOT_RUN
    assert worst([GateStatus.NOT_RUN, GateStatus.FAIL]) is GateStatus.FAIL
    with pytest.raises(ValueError):
        worst([])


def test_all_five_gates_run_even_after_a_failure():
    """RULES §7 reports every judged tribute with its numbers — all of them."""
    matrix, grid, selected = noise_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected, n_trials=200), FAST)
    assert len(verdict.gates) == 5
    assert verdict.gate("dsr").status is GateStatus.FAIL
    assert verdict.gate("regimes").value is not None  # ran anyway


def test_disposition_language_matches_the_status():
    matrix, grid, selected = good_sweep()
    passing = run_gauntlet(
        build(matrix, grid, selected), FAST, refit_fold=refit_from(matrix, selected)
    )
    assert "not alive" in passing.disposition

    unproven = run_gauntlet(build(matrix, grid, selected, label_times=None), FAST)
    assert unproven.status is GateStatus.NOT_RUN
    assert "not established" in unproven.disposition
    assert "no §9 death claimed" in unproven.disposition


def test_the_verdict_serializes_to_auditable_json():
    matrix, grid, selected = noise_sweep()
    verdict = run_gauntlet(
        build(matrix, grid, selected, tribute_id="H1-noise", n_trials=200),
        FAST,
        refit_fold=refit_from(matrix, selected),
    )
    payload = json.loads(verdict.to_json())
    assert payload["tribute_id"] == "H1-noise"
    assert payload["status"] == "FAIL"
    assert payload["n_trials"] == 200
    assert payload["scope"].startswith("SPEC §8 steps 2-6")
    assert [g["gate"] for g in payload["gates"]] == [
        "purged_cv", "dsr", "pbo", "regimes", "plateau"
    ]
    for gate in payload["gates"]:
        assert gate["threshold"]["rule"]
        assert gate["threshold"]["source"]
        assert gate["comparison"]
    dsr = next(g for g in payload["gates"] if g["gate"] == "dsr")
    assert dsr["detail"]["sr_star"] == pytest.approx(verdict.gate("dsr").detail["sr_star"])
    assert dsr["detail"]["undeflated_psr_vs_zero"] > 0.999


def test_render_shows_number_then_rule_for_every_gate():
    matrix, grid, selected = noise_sweep()
    text = run_gauntlet(build(matrix, grid, selected, n_trials=200), FAST).render()
    for gate in ("purged_cv", "dsr", "pbo", "regimes", "plateau"):
        assert gate in text
    assert "PBO < 0.20" in text
    assert "disposition:" in text
    assert "still required for RULES §2 ALIVE:" in text


def test_gate_lookup_is_explicit_about_misses():
    matrix, grid, selected = good_sweep()
    verdict = run_gauntlet(build(matrix, grid, selected), FAST)
    with pytest.raises(KeyError, match="prosecutor"):
        verdict.gate("prosecutor")


def test_a_verdict_needs_gates():
    with pytest.raises(ValueError, match="no gates"):
        Verdict(tribute_id="empty", gates=(), n_trials=1)


# =============================================================================
# Input contract
# =============================================================================


@pytest.mark.parametrize(
    "kwargs, match",
    [
        (dict(returns_matrix=np.ones(10)), "must be 2-D"),
        (dict(returns_matrix=np.full((10, 2), np.nan)), "NaN/inf"),
        (dict(returns_matrix=np.ones((10, 1)), param_grid=[{"a": 1.0}]), "at least 2 configurations"),
        (dict(param_grid=[{"a": 1.0}]), "must be aligned"),
        (dict(param_grid=[{"a": 1.0}, {"b": 2.0}]), "same parameters"),
        (dict(param_grid=[{}, {}]), "no parameters"),
        (dict(selected_index=9), "out of range"),
        (dict(n_trials=0), "integer >= 1"),
        (dict(sr_variance=-1.0), "sr_variance"),
        (dict(label_times=pd.Series([1, 2])), "one label interval per observation"),
        (dict(regime_labels=["a", "b"]), "one label per observation"),
    ],
)
def test_sweep_output_validation(kwargs, match):
    base = dict(
        returns_matrix=np.random.default_rng(0).normal(size=(10, 2)),
        param_grid=[{"a": 1.0}, {"a": 2.0}],
        selected_index=0,
        n_trials=5,
    )
    base.update(kwargs)
    with pytest.raises(ValueError, match=match):
        SweepOutput(**base)


def test_the_trial_count_must_come_from_exactly_one_source():
    base = dict(
        returns_matrix=np.random.default_rng(0).normal(size=(10, 2)),
        param_grid=[{"a": 1.0}, {"a": 2.0}],
        selected_index=0,
    )
    with pytest.raises(ValueError, match="exactly one of n_trials"):
        SweepOutput(**base)
    with pytest.raises(ValueError, match="exactly one of n_trials"):
        SweepOutput(**base, n_trials=5, registry=FakeRegistry(5))


def test_a_zero_valued_selected_parameter_is_rejected_not_silently_skipped():
    """±50% of 0 is 0: the axis would never be perturbed."""
    grid = [{"threshold": 0.0}, {"threshold": 1.0}, {"threshold": 2.0}]
    matrix = np.random.default_rng(0).normal(0.05, 1.0, size=(200, 3))
    verdict = run_gauntlet(build(matrix, grid, 0), FAST)
    gate = verdict.gate("plateau")
    assert gate.status is GateStatus.NOT_RUN
    assert "cannot be perturbed multiplicatively" in gate.reason
