"""The filed record: serialisable, reproducible, and carrying no verdict.

SPEC §8.7 stores both memos with the tribute, and RULES §2 is applied
elsewhere. So the filing has to be a faithful, JSON-safe transcript of the
argument — and it has to stay out of the judgment business, because a
component that both argues and decides argues toward the decision it wants.
"""
from __future__ import annotations

import json

from prosecutor import Prosecutor, ScriptedLlmClient
from prosecutor.record import ProsecutorFiling
from tests.prosecutor.fixtures import clean_dossier, defective_dossier

CLOCK = lambda: "2026-08-07T12:00:00+00:00"  # noqa: E731 - test determinism


def filing(dossier=None, client=None):
    return Prosecutor(client, clock=CLOCK).file(dossier or defective_dossier())


# --- no verdict --------------------------------------------------------------


def test_the_filing_records_no_verdict():
    record = filing().to_dict()
    assert record["verdict"] is None


def test_the_filing_exposes_no_pass_fail_surface():
    """gamemaker/verdict.py owns RULES §2; nothing here may pre-empt it."""
    banned = {"verdict", "passed", "pass_", "failed", "graduated", "alive", "decide", "judge"}
    surface = {name for name in dir(ProsecutorFiling) if not name.startswith("_")}
    assert surface & banned == set()


def test_the_memo_says_who_owns_the_verdict():
    assert "gamemaker/verdict.py" in filing().to_markdown()


# --- serialisation -----------------------------------------------------------


def test_the_record_is_json_safe():
    record = filing().to_dict()
    assert json.loads(json.dumps(record)) == record


def test_the_record_carries_every_charge_with_its_evidence():
    record = filing().to_dict()
    assert len(record["charges"]) == 3
    for charge in record["charges"]:
        assert charge["citations"]
        assert charge["severity"] in {"material", "minor"}
        assert charge["origin"] in {"deterministic", "llm"}
        assert set(charge["citations"][0]) == {"source", "value", "note"}


def test_the_record_carries_the_blocking_set_by_code():
    record = filing().to_dict()
    assert set(record["unanswered_material_charges"]) == {
        "SINGLE_REGIME_DEPENDENCE",
        "MECHANISM_DOES_NOT_EXPLAIN_EDGE",
    }


def test_defense_responses_are_paired_with_their_charges():
    record = filing().to_dict()
    assert {d["charge_code"] for d in record["defense"]} == {
        c["code"] for c in record["charges"]
    }


def test_dropped_llm_claims_are_recorded_rather_than_silently_binned():
    client = ScriptedLlmClient(["not json at all", "{}"])
    record = filing(client=client).to_dict()
    assert record["dropped_llm_claims"]
    assert record["dropped_llm_claims"][0]["reason"]


# --- reproducibility ---------------------------------------------------------


def test_two_filings_of_the_same_dossier_are_identical():
    assert filing().to_dict() == filing().to_dict()


def test_the_clock_is_injected_so_the_record_is_deterministic():
    assert filing().filed_at == "2026-08-07T12:00:00+00:00"


def test_the_default_clock_produces_an_iso_utc_stamp():
    from prosecutor.prosecutor import utc_now_iso

    stamp = utc_now_iso()
    assert stamp.endswith("+00:00") and stamp[4] == "-"


# --- the memo ----------------------------------------------------------------


def test_the_memo_groups_charges_by_persona():
    memo = filing().to_markdown()
    assert "## The statistician" in memo
    assert "## The macro skeptic" in memo
    assert "## The microstructure" not in memo  # nothing to charge there on this fixture


def test_the_memo_of_a_clean_record_says_so_plainly():
    memo = filing(clean_dossier()).to_markdown()
    assert "0 charge(s), 0 material" in memo
    assert "None. Every material charge is answered" in memo


def test_the_memo_shows_the_defense_under_each_charge():
    memo = filing().to_markdown()
    assert memo.count("**Defense (") == 3


def test_the_memo_marks_llm_charges_as_llm():
    client = ScriptedLlmClient(
        [
            json.dumps(
                {
                    "charges": [
                        {
                            "code": "CROWDED_TRADE",
                            "persona": "macro_skeptic",
                            "severity": "minor",
                            "claim": "This is a widely published signal.",
                            "reasoning": "The stated mechanism is a textbook one.",
                            "citations": [{"source": "manifest.mechanism", "note": "as filed"}],
                        }
                    ]
                }
            ),
            "{}",
        ]
    )
    memo = filing(client=client).to_markdown()
    assert "### CROWDED_TRADE — minor (LLM)" in memo


def test_the_filing_digest_carries_the_headline_numbers():
    digest = filing().dossier_digest
    assert digest["n_trades"] == 12
    assert digest["regimes"] == ["2021_bull", "2022_deleveraging", "2023_24_chop"]
    assert digest["net_edge_bps"] == 111.0
