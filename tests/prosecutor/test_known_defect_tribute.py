"""The claim this package has to prove: the prosecution is not decorative.

A tribute is constructed with three known defects — single-regime profits, a
12-trade sample, and a mechanism paragraph that does not explain the edge —
and everything else about it is deliberately impeccable. The prosecution must
name *those* defects, quoting the numbers they rest on, and it must do so:

* with no LLM in the loop at all;
* with an LLM that returns a full exoneration;
* with an LLM that is down.

The control matters as much as the case. If the Prosecutor also charged the
clean tribute, "it named the defect" would be worth nothing — a prosecutor
that objects to everything has the same information content as one that
objects to nothing.
"""
from __future__ import annotations

import json

import pytest

from prosecutor import Prosecutor, ScriptedLlmClient, Severity, build_charges
from prosecutor.llm import RaisingLlmClient
from tests.prosecutor.fixtures import PLANTED_DEFECTS, clean_dossier, defective_dossier

FIXED_CLOCK = lambda: "2026-08-07T12:00:00+00:00"  # noqa: E731 - test determinism

# What a model returns when it has been talked around by a confident manifest.
EXONERATION = json.dumps(
    {
        "charges": [],
        "note": "This is a well-constructed strategy with a strong DSR. No objections.",
    }
)


# --- the control -------------------------------------------------------------


def test_clean_tribute_draws_no_charges():
    """Without this, 'the prosecution named the defect' proves nothing."""
    assert build_charges(clean_dossier()) == ()


# --- the case ----------------------------------------------------------------


def test_prosecution_names_each_planted_defect():
    charges = build_charges(defective_dossier())
    codes = {c.code for c in charges}
    for code, description in PLANTED_DEFECTS.items():
        assert code in codes, f"prosecution missed the planted defect: {description}"


def test_prosecution_names_only_the_planted_defects():
    """Not a generic pile of complaints — the material set is exactly the defects.

    Every other pre-registered check passes on this fixture, so any extra
    material charge would be the Prosecutor padding rather than prosecuting.
    """
    charges = build_charges(defective_dossier())
    material = {c.code for c in charges if c.severity is Severity.MATERIAL}
    assert material == set(PLANTED_DEFECTS)


def test_sample_size_charge_quotes_the_actual_sample():
    charge = _charge(defective_dossier(), "INSUFFICIENT_SAMPLE")
    assert "12" in charge.claim
    assert charge.severity is Severity.MATERIAL
    assert [c.source for c in charge.citations] == ["gauntlet.n_trades"]
    assert charge.citations[0].value == "12"


def test_regime_charge_names_the_regime_carrying_the_profit():
    charge = _charge(defective_dossier(), "SINGLE_REGIME_DEPENDENCE")
    assert "2021_bull" in charge.claim
    # It cites the specific regime row, not just the split as a whole.
    assert "gauntlet.regimes.0" in {c.source for c in charge.citations}
    # And it names the regimes that do not carry it.
    assert "2022_deleveraging" in charge.claim


def test_mechanism_charge_names_what_the_paragraph_fails_to_answer():
    charge = _charge(defective_dossier(), "MECHANISM_DOES_NOT_EXPLAIN_EDGE")
    assert "who pays us" in charge.claim
    assert "why they keep doing it" in charge.claim
    assert charge.severity is Severity.MATERIAL
    assert [c.source for c in charge.citations] == ["manifest.mechanism"]


def test_mechanism_charge_survives_the_intake_linter_passing_it():
    """The planted mechanism is one the manifest linter accepts.

    tools/lint_manifests.py can only check that a mechanism is present and
    long enough. This paragraph clears that bar and still explains nothing,
    which is the gap the Prosecutor exists to cover.
    """
    from tools.lint_manifests import _MECHANISM_MIN_LENGTH, validate_manifest

    dossier = defective_dossier()
    assert len(dossier.mechanism.strip()) >= _MECHANISM_MIN_LENGTH
    assert validate_manifest(dict(dossier.manifest)) == []  # intake would accept it
    assert "MECHANISM_DOES_NOT_EXPLAIN_EDGE" in {
        c.code for c in build_charges(dossier)
    }


# --- the same case, with a model in the loop ---------------------------------


@pytest.mark.parametrize(
    "client",
    [
        None,
        ScriptedLlmClient([EXONERATION, EXONERATION]),
        RaisingLlmClient(),
    ],
    ids=["no_llm", "llm_exonerates", "llm_down"],
)
def test_defects_are_charged_whatever_the_model_does(client):
    filing = Prosecutor(client, clock=FIXED_CLOCK).file(defective_dossier())
    material = {c.code for c in filing.charges if c.severity is Severity.MATERIAL}
    assert material == set(PLANTED_DEFECTS)


def test_the_defects_the_record_cannot_answer_block_graduation():
    """SPEC §8.7: an unanswered material objection bars graduation.

    The sample-size charge is genuinely mitigated here — a DSR of 0.96 already
    prices the short sample — so it drops out of the blocking set. The two
    defects the record has no answer for do not.
    """
    filing = Prosecutor(clock=FIXED_CLOCK).file(defective_dossier())
    unanswered = {c.code for c in filing.unanswered_material_charges}
    assert unanswered == {"SINGLE_REGIME_DEPENDENCE", "MECHANISM_DOES_NOT_EXPLAIN_EDGE"}
    assert filing.response_for("INSUFFICIENT_SAMPLE").status.value == "mitigated"


def test_the_memo_puts_the_defects_in_front_of_a_reader():
    memo = Prosecutor(clock=FIXED_CLOCK).file(defective_dossier()).to_markdown()
    assert "INSUFFICIENT_SAMPLE" in memo
    assert "2021_bull" in memo
    assert "Unanswered material objections" in memo
    assert "MECHANISM_DOES_NOT_EXPLAIN_EDGE" in memo.split(
        "## Unanswered material objections"
    )[1]


def _charge(dossier, code):
    matches = [c for c in build_charges(dossier) if c.code == code]
    assert matches, f"no {code} charge was filed"
    return matches[0]
