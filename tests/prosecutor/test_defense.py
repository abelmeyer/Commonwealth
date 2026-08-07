"""The defense must be strong where the record supports it and silent where it does not.

The failure mode this guards against is a defense that always finds something
to say. If every charge comes back "answered", the SPEC §8.7 graduation bar
("unanswered material objection → no graduation") is decorative in the other
direction — so the tests below check both that real exculpatory evidence is
used, and that its absence is reported as absence.
"""
from __future__ import annotations

from prosecutor.charges import Severity, build_charges
from prosecutor.defense import ResponseStatus, build_defense, unresolved_material
from prosecutor.dossier import CostReport, RegimeResult, TributeDossier
from tests.prosecutor.fixtures import (
    clean_gauntlet,
    defective_dossier,
    dossier_with,
    manifest,
)


def respond(dossier):
    charges = build_charges(dossier)
    return charges, {r.charge_code: r for r in build_defense(dossier, charges)}


# --- the honest default ------------------------------------------------------


def test_a_charge_resting_on_a_gap_is_unanswered_not_argued_away():
    _, responses = respond(dossier_with(trials_at_entry=None))
    response = responses["MULTIPLE_TESTING_UNDISCLOSED"]
    assert response.status is ResponseStatus.UNANSWERED
    assert not response.answers_the_charge
    assert "silent" in response.rebuttal


def test_a_charge_resting_on_a_reported_number_is_conceded():
    _, responses = respond(dossier_with(pbo=0.8))
    response = responses["PBO_ABOVE_BAR"]
    assert response.status is ResponseStatus.CONCEDED
    assert not response.answers_the_charge


def test_every_charge_gets_exactly_one_response():
    dossier = defective_dossier()
    charges = build_charges(dossier)
    responses = build_defense(dossier, charges)
    assert [r.charge_code for r in responses] == [c.code for c in charges]


# --- where the record genuinely helps ----------------------------------------


def test_a_short_sample_with_a_strong_dsr_is_mitigated():
    _, responses = respond(dossier_with(n_trades=20, dsr=0.97))
    response = responses["INSUFFICIENT_SAMPLE"]
    assert response.status is ResponseStatus.MITIGATED
    assert "0.97" in response.rebuttal
    assert {c.source for c in response.citations} == {"gauntlet.dsr", "gauntlet.n_trades"}


def test_a_short_sample_with_a_weak_dsr_gets_no_free_pass():
    _, responses = respond(dossier_with(n_trades=20, dsr=0.4))
    assert responses["INSUFFICIENT_SAMPLE"].status is ResponseStatus.CONCEDED


def test_regime_dependence_declared_in_advance_is_mitigated():
    """Declared conditionality is a Cryochamber case, not a concealed bet."""
    declared = (
        "This edge is explicitly conditional on a deleveraging regime: forced sellers "
        "unwinding levered positions are structurally required to pay liquidity, and we "
        "are paid to supply it. Outside that regime we expect nothing, which is why the "
        "kill criteria below include a regime predicate rather than a performance floor."
    )
    dossier = TributeDossier(
        "T-0003",
        manifest(mechanism=declared),
        clean_gauntlet(
            regimes=(
                RegimeResult("2022_deleveraging", total_return_pct=40.0),
                RegimeResult("2021_bull", total_return_pct=-2.0),
            )
        ),
    )
    _, responses = respond(dossier)
    response = responses["SINGLE_REGIME_DEPENDENCE"]
    assert response.status is ResponseStatus.MITIGATED
    assert "Cryochamber" in response.rebuttal


def test_undeclared_regime_dependence_is_conceded():
    assert (
        respond(defective_dossier())[1]["SINGLE_REGIME_DEPENDENCE"].status
        is ResponseStatus.CONCEDED
    )


def test_a_pre_committed_drawdown_limit_answers_a_catastrophic_regime_loss():
    dossier = dossier_with(
        regimes=(
            RegimeResult("2021_bull", total_return_pct=60.0),
            RegimeResult("2022_deleveraging", total_return_pct=-45.0),
            RegimeResult("2025_26", total_return_pct=25.0),
        )
    )
    _, responses = respond(dossier)
    response = responses["CATASTROPHIC_REGIME_LOSS"]
    assert response.status is ResponseStatus.MITIGATED
    assert "8%" in response.rebuttal  # the kill criterion from the manifest
    assert [c.source for c in response.citations] == ["manifest.kill_criteria"]


def test_without_a_drawdown_kill_criterion_the_regime_loss_stands():
    stripped = dict(manifest())
    stripped["kill_criteria"] = [{"dsr_below": 0.0}]
    dossier = TributeDossier(
        "T-0004",
        stripped,
        clean_gauntlet(
            regimes=(
                RegimeResult("2021_bull", total_return_pct=60.0),
                RegimeResult("2022_deleveraging", total_return_pct=-45.0),
                RegimeResult("2025_26", total_return_pct=25.0),
            )
        ),
    )
    _, responses = respond(dossier)
    assert responses["CATASTROPHIC_REGIME_LOSS"].status is ResponseStatus.CONCEDED


def test_a_measured_beta_answers_the_missing_benchmark_comparison():
    _, responses = respond(dossier_with(benchmark_sharpe=None, beta_to_benchmark=0.1))
    assert responses["NO_BENCHMARK_COMPARISON"].status is ResponseStatus.MITIGATED


def test_no_benchmark_and_no_beta_is_unanswered():
    _, responses = respond(dossier_with(benchmark_sharpe=None, beta_to_benchmark=None))
    assert responses["NO_BENCHMARK_COMPARISON"].status is ResponseStatus.UNANSWERED


def test_a_thin_but_real_net_edge_under_a_real_fill_model_is_mitigated():
    costs = CostReport(
        net_of_costs=True,
        slippage_model="recorded_l2",
        gross_edge_bps=10.0,
        cost_bps=6.0,
        capacity_estimate_usd=1e7,
    )
    _, responses = respond(dossier_with(costs=costs))
    assert responses["EDGE_MOSTLY_CONSUMED_BY_COSTS"].status is ResponseStatus.MITIGATED


# --- the blocking set --------------------------------------------------------


def test_mitigated_material_charges_leave_the_blocking_set():
    dossier = dossier_with(n_trades=20, dsr=0.97)
    charges = build_charges(dossier)
    responses = build_defense(dossier, charges)
    assert "INSUFFICIENT_SAMPLE" in {c.code for c in charges}
    assert "INSUFFICIENT_SAMPLE" not in {c.code for c in unresolved_material(charges, responses)}


def test_minor_charges_never_enter_the_blocking_set():
    dossier = dossier_with(benchmark_sharpe=None, beta_to_benchmark=None)
    charges = build_charges(dossier)
    blocking = unresolved_material(charges, build_defense(dossier, charges))
    assert all(c.severity is Severity.MATERIAL for c in blocking)
    assert "NO_BENCHMARK_COMPARISON" not in {c.code for c in blocking}


def test_a_material_charge_with_no_response_at_all_still_blocks():
    """Dropping a response must never look like answering the charge."""
    dossier = dossier_with(pbo=0.8)
    charges = build_charges(dossier)
    assert unresolved_material(charges, responses=())
