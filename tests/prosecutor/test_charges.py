"""Each detector against a dossier whose defect is known by construction.

The control (``clean_dossier``) draws no charges, so every test here changes
exactly one thing and asserts that exactly one charge appears. Thresholds are
tested at the pre-registered boundary in both directions, because a bar that is
only tested on one side is a bar nobody has checked.
"""
from __future__ import annotations

import pytest

from prosecutor.charges import (
    CATASTROPHIC_REGIME_RETURN_PCT,
    HIDDEN_BETA_LIMIT,
    Persona,
    Severity,
    build_charges,
)
from prosecutor.dossier import AuditFinding, CostReport, RegimeResult, is_missing
from tests.prosecutor.fixtures import (
    HOLLOW_MECHANISM,
    SOUND_MECHANISM,
    clean_dossier,
    dossier_with,
    dossier_with_mechanism,
    empty_gauntlet_dossier,
)


def codes(dossier):
    return {c.code for c in build_charges(dossier)}


def severity_of(dossier, code):
    for charge in build_charges(dossier):
        if charge.code == code:
            return charge.severity
    return None


# --- the control -------------------------------------------------------------


def test_a_clean_record_is_not_charged():
    assert build_charges(clean_dossier()) == ()


# --- the statistician --------------------------------------------------------


@pytest.mark.parametrize(
    "n_trades,expected",
    [(29, Severity.MATERIAL), (30, Severity.MINOR), (99, Severity.MINOR), (100, None)],
)
def test_sample_size_bands(n_trades, expected):
    assert severity_of(dossier_with(n_trades=n_trades), "INSUFFICIENT_SAMPLE") is expected


@pytest.mark.parametrize(
    "dsr,expected",
    [(0.79, Severity.MATERIAL), (0.80, Severity.MINOR), (0.94, Severity.MINOR), (0.95, None)],
)
def test_dsr_bands_follow_rules_2(dsr, expected):
    assert severity_of(dossier_with(dsr=dsr), "DSR_BELOW_BAR") is expected


def test_missing_dsr_is_charged_as_an_absence():
    charges = [c for c in build_charges(dossier_with(dsr=None)) if c.code == "DSR_UNREPORTED"]
    assert charges and charges[0].rests_on_absence
    assert charges[0].severity is Severity.MATERIAL


@pytest.mark.parametrize(
    "pbo,expected",
    [(0.19, None), (0.20, Severity.MINOR), (0.50, Severity.MINOR), (0.51, Severity.MATERIAL)],
)
def test_pbo_bands_follow_rules_2(pbo, expected):
    assert severity_of(dossier_with(pbo=pbo), "PBO_ABOVE_BAR") is expected


def test_undisclosed_trial_count_is_material():
    assert "MULTIPLE_TESTING_UNDISCLOSED" in codes(dossier_with(trials_at_entry=None))


def test_failed_plateau_is_charged_and_quotes_both_sharpes():
    charge = _one(dossier_with(plateau_passed=False), "SHARP_PARAMETER_PEAK")
    assert "1.41" in charge.claim and "1.22" in charge.claim


def test_untested_plateau_is_its_own_charge():
    assert "PLATEAU_UNTESTED" in codes(dossier_with(plateau_passed=None))


def test_embargo_shorter_than_the_label_horizon_is_leakage():
    charge = _one(
        dossier_with(embargo_bars=4, label_horizon_bars=8), "EMBARGO_SHORTER_THAN_HORIZON"
    )
    assert charge.severity is Severity.MATERIAL
    assert {c.source for c in charge.citations} == {
        "gauntlet.embargo_bars",
        "gauntlet.label_horizon_bars",
    }


def test_embargo_equal_to_the_horizon_passes():
    assert "EMBARGO_SHORTER_THAN_HORIZON" not in codes(
        dossier_with(embargo_bars=8, label_horizon_bars=8)
    )


def test_audit_fail_is_material_and_audit_fix_is_minor():
    failed = dossier_with(
        audit_findings=(
            AuditFinding("lookahead", "FAIL", "signal reads the close it trades"),
            AuditFinding("fees_and_slippage", "FIX", "funding not accrued"),
        )
    )
    found = {c.code: c for c in build_charges(failed)}
    assert found["AUDIT_FAIL_LOOKAHEAD"].severity is Severity.MATERIAL
    assert "signal reads the close it trades" in found["AUDIT_FAIL_LOOKAHEAD"].claim
    assert found["AUDIT_FIX_FEES_AND_SLIPPAGE"].severity is Severity.MINOR


# --- the microstructure trader -----------------------------------------------


def test_gross_returns_are_charged():
    costs = CostReport(net_of_costs=False, slippage_model="recorded_l2", capacity_estimate_usd=1e7)
    assert "COSTS_NOT_APPLIED" in codes(dossier_with(costs=costs))


def test_flat_slippage_is_charged_because_rules_3_forbids_it():
    costs = CostReport(net_of_costs=True, slippage_model="flat_2bps", capacity_estimate_usd=1e7)
    charge = _one(dossier_with(costs=costs), "FLAT_SLIPPAGE_ASSUMPTION")
    assert charge.severity is Severity.MATERIAL
    assert "RULES §3" in charge.rule


def test_edge_inside_costs_is_material():
    costs = CostReport(
        net_of_costs=True,
        slippage_model="recorded_l2",
        gross_edge_bps=5.0,
        cost_bps=6.0,
        capacity_estimate_usd=1e7,
    )
    charge = _one(dossier_with(costs=costs), "EDGE_INSIDE_COSTS")
    assert charge.persona is Persona.MICROSTRUCTURE


def test_costs_taking_over_half_the_gross_edge_is_a_minor_charge():
    costs = CostReport(
        net_of_costs=True,
        slippage_model="recorded_l2",
        gross_edge_bps=10.0,
        cost_bps=6.0,
        capacity_estimate_usd=1e7,
    )
    assert severity_of(dossier_with(costs=costs), "EDGE_MOSTLY_CONSUMED_BY_COSTS") is Severity.MINOR


def test_capacity_below_intended_size_is_material():
    costs = CostReport(
        net_of_costs=True,
        slippage_model="recorded_l2",
        capacity_estimate_usd=250_000.0,
        intended_size_usd=2_000_000.0,
    )
    charge = _one(dossier_with(costs=costs), "CAPACITY_BELOW_INTENDED_SIZE")
    assert "250,000" in charge.claim and "2,000,000" in charge.claim


def test_missing_capacity_estimate_is_a_minor_absence():
    costs = CostReport(net_of_costs=True, slippage_model="recorded_l2")
    charge = _one(dossier_with(costs=costs), "CAPACITY_UNREPORTED")
    assert charge.severity is Severity.MINOR and charge.rests_on_absence


# --- the macro skeptic -------------------------------------------------------


def test_profit_from_one_regime_only():
    regimes = (
        RegimeResult("2021_bull", sharpe=3.0, total_return_pct=50.0),
        RegimeResult("2022_deleveraging", sharpe=-0.4, total_return_pct=-5.0),
    )
    charge = _one(dossier_with(regimes=regimes), "SINGLE_REGIME_DEPENDENCE")
    assert "2021_bull" in charge.claim


def test_profit_concentrated_in_one_regime_above_the_line():
    """Every regime profitable, but 85% of the profit from one of them."""
    regimes = (
        RegimeResult("2021_bull", total_return_pct=85.0),
        RegimeResult("2023_24_chop", total_return_pct=8.0),
        RegimeResult("2025_26", total_return_pct=7.0),
    )
    charge = _one(dossier_with(regimes=regimes), "SINGLE_REGIME_DEPENDENCE")
    assert "85%" in charge.claim


def test_evenly_spread_profit_is_not_charged():
    regimes = (
        RegimeResult("2021_bull", total_return_pct=20.0),
        RegimeResult("2023_24_chop", total_return_pct=18.0),
        RegimeResult("2025_26", total_return_pct=16.0),
    )
    assert "SINGLE_REGIME_DEPENDENCE" not in codes(dossier_with(regimes=regimes))


def test_one_untested_regime_is_no_regime_test_at_all():
    regimes = (RegimeResult("2021_bull", total_return_pct=50.0),)
    charge = _one(dossier_with(regimes=regimes), "REGIME_COVERAGE_MISSING")
    assert charge.rests_on_absence


def test_regimes_reported_without_numbers_do_not_count_as_coverage():
    regimes = (RegimeResult("2021_bull"), RegimeResult("2022_deleveraging"))
    assert "REGIME_COVERAGE_MISSING" in codes(dossier_with(regimes=regimes))


def test_catastrophic_regime_loss_is_charged_separately():
    regimes = (
        RegimeResult("2021_bull", total_return_pct=60.0),
        RegimeResult("2022_deleveraging", total_return_pct=CATASTROPHIC_REGIME_RETURN_PCT - 1),
        RegimeResult("2025_26", total_return_pct=30.0),
    )
    charge = _one(dossier_with(regimes=regimes), "CATASTROPHIC_REGIME_LOSS")
    assert "2022_deleveraging" in charge.claim


@pytest.mark.parametrize("beta,charged", [(HIDDEN_BETA_LIMIT - 0.01, False), (HIDDEN_BETA_LIMIT, True)])
def test_hidden_beta_boundary(beta, charged):
    assert ("HIDDEN_BETA" in codes(dossier_with(beta_to_benchmark=beta))) is charged


def test_negative_beta_counts_too():
    assert "HIDDEN_BETA" in codes(dossier_with(beta_to_benchmark=-0.6))


def test_missing_benchmark_is_a_minor_absence():
    assert severity_of(dossier_with(benchmark_sharpe=None), "NO_BENCHMARK_COMPARISON") is (
        Severity.MINOR
    )


# --- the mechanism -----------------------------------------------------------


def test_sound_mechanism_is_not_charged():
    assert "MECHANISM_DOES_NOT_EXPLAIN_EDGE" not in codes(dossier_with_mechanism(SOUND_MECHANISM))


def test_mechanism_answering_neither_question_is_material():
    charge = _one(dossier_with_mechanism(HOLLOW_MECHANISM), "MECHANISM_DOES_NOT_EXPLAIN_EDGE")
    assert charge.severity is Severity.MATERIAL


def test_mechanism_answering_half_the_question_is_minor():
    """Names the payer, gives no reason the payment persists."""
    half = (
        "Perpetual leveraged longs are the ones paying here: we take the other side of the "
        "funding leg they pay and we collect it on every print. The backtest shows this is "
        "worth about forty basis points a month across the top hundred instruments, which "
        "is what the entry and exit rules below are designed to harvest."
    )
    assert severity_of(dossier_with_mechanism(half), "MECHANISM_DOES_NOT_EXPLAIN_EDGE") is (
        Severity.MINOR
    )


def test_missing_mechanism_is_material():
    from prosecutor.dossier import TributeDossier
    from tests.prosecutor.fixtures import clean_gauntlet, manifest

    stripped = dict(manifest())
    stripped["mechanism"] = "  "
    dossier = TributeDossier("T-0002", stripped, clean_gauntlet())
    assert "MECHANISM_MISSING" in codes(dossier)


def test_unfilled_template_mechanism_is_material():
    template = (
        "One-paragraph economic mechanism: who pays us and why they keep doing it. "
        "REQUIRED. No mechanism, no entry."
    )
    assert "MECHANISM_IS_TEMPLATE" in codes(dossier_with_mechanism(template))


def test_result_in_the_opposite_direction_to_the_pre_registration():
    charge = _one(dossier_with(total_return_pct=-30.0), "MECHANISM_SIGN_MISMATCH")
    assert "positive" in charge.claim and "negative" in charge.claim


# --- properties every charge must have ---------------------------------------


def test_every_charge_cites_evidence_that_resolves():
    """A charge citing a path that is not in the dossier is not evidence."""
    for dossier in (empty_gauntlet_dossier(), clean_dossier(), _maximally_broken()):
        for charge in build_charges(dossier):
            assert charge.citations, f"{charge.code} cites nothing"
            for citation in charge.citations:
                assert not is_missing(dossier.resolve(citation.source)), (
                    f"{charge.code} cites unresolvable path {citation.source}"
                )


def test_charges_are_ordered_material_first_then_by_persona():
    charges = build_charges(_maximally_broken())
    severities = [c.severity for c in charges]
    assert severities == sorted(severities, key=lambda s: 0 if s is Severity.MATERIAL else 1)
    material_personas = [c.persona for c in charges if c.severity is Severity.MATERIAL]
    order = {Persona.STATISTICIAN: 0, Persona.MICROSTRUCTURE: 1, Persona.MACRO_SKEPTIC: 2}
    assert material_personas == sorted(material_personas, key=lambda p: order[p])


def test_a_record_that_reported_almost_nothing_is_charged_on_every_absence():
    found = codes(empty_gauntlet_dossier())
    assert {
        "DSR_UNREPORTED",
        "PBO_UNREPORTED",
        "PLATEAU_UNTESTED",
        "EMBARGO_UNREPORTED",
        "MULTIPLE_TESTING_UNDISCLOSED",
        "COST_BASIS_UNREPORTED",
        "SLIPPAGE_MODEL_UNREPORTED",
        "REGIME_COVERAGE_MISSING",
        "INSUFFICIENT_SAMPLE",
    } <= found


def test_all_three_personas_are_represented_when_the_record_is_bad():
    personas = {c.persona for c in build_charges(_maximally_broken())}
    assert personas == set(Persona)


def _one(dossier, code):
    matches = [c for c in build_charges(dossier) if c.code == code]
    assert matches, f"expected a {code} charge, got {sorted(codes(dossier))}"
    return matches[0]


def _maximally_broken():
    from prosecutor.dossier import GauntletReport, TributeDossier
    from tests.prosecutor.fixtures import manifest

    return TributeDossier(
        tribute_id="T-0666",
        manifest=manifest(mechanism=HOLLOW_MECHANISM),
        gauntlet=GauntletReport(
            n_trades=9,
            total_return_pct=-4.0,
            dsr=0.1,
            pbo=0.8,
            plateau_passed=False,
            plateau_max_sharpe=3.0,
            plateau_median_sharpe=0.2,
            regimes=(
                RegimeResult("2021_bull", total_return_pct=60.0),
                RegimeResult("2022_deleveraging", total_return_pct=-40.0),
            ),
            audit_findings=(AuditFinding("lookahead", "FAIL", "peeks"),),
            embargo_bars=0,
            label_horizon_bars=8,
            beta_to_benchmark=0.9,
            costs=CostReport(net_of_costs=False, slippage_model="flat_1bp"),
        ),
    )
