"""The cheap-model checklist audit: step 1 of the gauntlet (SPEC §8).

Good-response parsing is the easy case. The tests that matter are the ones
where the model does not cooperate — a malformed reply, a refusal, a
truncated payload, or a response that quietly skips one of the ten checks —
because RULES §2's conjunctive rule means any one of those must block a
pass, never default to PASS (the direction a reporting bug would naturally
fall). Every LLM call here goes through ``FakeLlmClient``; nothing in this
file touches a network.
"""
from __future__ import annotations

import json

import pytest

from audits.checklist import (
    CHECK_DESCRIPTIONS,
    CHECKS,
    CheckStatus,
    build_prompt,
    run_checklist,
)
from tests.audits.fakes import FakeLlmClient


def _all_status(status: str) -> str:
    return json.dumps({check: {"status": status, "detail": "ok"} for check in CHECKS})


# -- the ten checks themselves -------------------------------------------------

def test_ten_checks_match_spec_8_step_1():
    assert len(CHECKS) == 10
    assert len(set(CHECKS)) == 10
    assert set(CHECK_DESCRIPTIONS) == set(CHECKS)
    assert CHECKS == (
        "lookahead",
        "survivorship",
        "leakage",
        "cherry_picked_dates",
        "unrealistic_fills",
        "missing_fees_slippage",
        "too_few_trades",
        "parameter_sensitivity",
        "regime_dependence",
        "benchmark_comparison",
    )


# -- the happy path -------------------------------------------------------------

def test_all_pass_response_yields_passed_report():
    client = FakeLlmClient(_all_status("PASS"))
    report = run_checklist(client, "T-0001")

    assert report.passed
    assert report.parse_error is None
    assert len(report.results) == 10
    assert {r.check for r in report.results} == set(CHECKS)
    assert all(r.status == CheckStatus.PASS for r in report.results)


def test_single_fail_blocks_the_whole_report():
    payload = json.loads(_all_status("PASS"))
    payload["leakage"] = {"status": "FAIL", "detail": "features use future folds"}
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0002")

    assert not report.passed
    leakage = next(r for r in report.results if r.check == "leakage")
    assert leakage.status == CheckStatus.FAIL
    assert leakage.detail == "features use future folds"


def test_fix_status_also_blocks_a_pass():
    payload = json.loads(_all_status("PASS"))
    payload["too_few_trades"] = {"status": "FIX", "detail": "only 12 trades"}
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0003")

    assert not report.passed
    assert next(r for r in report.results if r.check == "too_few_trades").status == CheckStatus.FIX


def test_plain_string_status_shorthand_is_accepted():
    payload = {check: "PASS" for check in CHECKS}
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0004")

    assert report.passed
    assert all(r.detail == "" for r in report.results)


def test_status_is_case_and_whitespace_tolerant():
    payload = {check: {"status": "  pass  ", "detail": ""} for check in CHECKS}
    client = FakeLlmClient(json.dumps(payload))

    assert run_checklist(client, "T-0005").passed


def test_code_fenced_json_is_unwrapped():
    body = _all_status("PASS")
    client = FakeLlmClient(f"```json\n{body}\n```")

    report = run_checklist(client, "T-0006")

    assert report.passed
    assert report.parse_error is None


# -- fail-closed: the interesting cases ----------------------------------------

def test_malformed_response_marks_every_check_not_run():
    client = FakeLlmClient("{not json at all, this is garbage")

    report = run_checklist(client, "T-0100")

    assert not report.passed
    assert report.parse_error is not None
    assert all(r.status == CheckStatus.NOT_RUN for r in report.results)
    assert len(report.results) == 10


def test_refusal_marks_every_check_not_run_not_pass():
    refusal = "I'm not able to help review this strategy for you."
    client = FakeLlmClient(refusal)

    report = run_checklist(client, "T-0101")

    assert not report.passed
    assert report.parse_error is not None
    assert report.raw_response == refusal
    assert all(r.status == CheckStatus.NOT_RUN for r in report.results)


def test_truncated_response_marks_every_check_not_run():
    full = _all_status("PASS")
    truncated = full[: len(full) // 2]  # cut off mid-object, invalid JSON
    client = FakeLlmClient(truncated)

    report = run_checklist(client, "T-0102")

    assert not report.passed
    assert report.parse_error is not None
    assert all(r.status == CheckStatus.NOT_RUN for r in report.results)


def test_response_omitting_one_check_marks_only_that_one_not_run():
    payload = json.loads(_all_status("PASS"))
    del payload["regime_dependence"]
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0103")

    assert not report.passed
    assert report.parse_error is None  # the JSON itself was fine
    by_check = {r.check: r for r in report.results}
    assert by_check["regime_dependence"].status == CheckStatus.NOT_RUN
    assert "omitted" in by_check["regime_dependence"].detail
    others = [r for r in report.results if r.check != "regime_dependence"]
    assert all(r.status == CheckStatus.PASS for r in others)


def test_unrecognized_status_value_is_not_run_not_pass():
    payload = json.loads(_all_status("PASS"))
    payload["benchmark_comparison"] = {"status": "MAYBE", "detail": "unclear"}
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0104")

    assert not report.passed
    result = next(r for r in report.results if r.check == "benchmark_comparison")
    assert result.status == CheckStatus.NOT_RUN


def test_model_cannot_self_report_not_run_as_an_escape_hatch():
    payload = json.loads(_all_status("PASS"))
    payload["lookahead"] = {"status": "NOT_RUN", "detail": "skipping this one"}
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0105")

    assert not report.passed
    result = next(r for r in report.results if r.check == "lookahead")
    assert result.status == CheckStatus.NOT_RUN
    assert "not a valid model verdict" in result.detail


def test_non_object_json_marks_every_check_not_run():
    client = FakeLlmClient(json.dumps(["PASS"] * 10))

    report = run_checklist(client, "T-0106")

    assert not report.passed
    assert report.parse_error is not None
    assert all(r.status == CheckStatus.NOT_RUN for r in report.results)


def test_empty_response_marks_every_check_not_run():
    client = FakeLlmClient("")

    report = run_checklist(client, "T-0107")

    assert not report.passed
    assert report.parse_error is not None
    assert all(r.status == CheckStatus.NOT_RUN for r in report.results)


def test_entry_with_missing_status_key_is_not_run():
    payload = json.loads(_all_status("PASS"))
    payload["survivorship"] = {"detail": "no status field here"}
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0108")

    result = next(r for r in report.results if r.check == "survivorship")
    assert result.status == CheckStatus.NOT_RUN


def test_entry_with_wrong_shape_is_not_run():
    payload = json.loads(_all_status("PASS"))
    payload["unrealistic_fills"] = 42
    client = FakeLlmClient(json.dumps(payload))

    report = run_checklist(client, "T-0109")

    result = next(r for r in report.results if r.check == "unrealistic_fills")
    assert result.status == CheckStatus.NOT_RUN


@pytest.mark.parametrize(
    "bad_response",
    [
        "{not json at all, this is garbage",
        "I'm not able to help review this strategy for you.",
        "",
        json.dumps(["PASS"] * 10),
        _all_status("PASS")[: len(_all_status("PASS")) // 2],
    ],
)
def test_no_failure_mode_ever_yields_a_passed_report(bad_response):
    client = FakeLlmClient(bad_response)
    report = run_checklist(client, "T-0200")
    assert report.passed is False


# -- the prompt -------------------------------------------------------------

def test_prompt_names_every_check_and_the_tribute():
    prompt = build_prompt("T-0300", {"mechanism": "funding carry", "trades": 400})

    assert "T-0300" in prompt
    assert "funding carry" in prompt
    for check in CHECKS:
        assert check in prompt


def test_prompt_handles_empty_context():
    prompt = build_prompt("T-0301", {})
    assert "T-0301" in prompt


def test_run_checklist_sends_exactly_one_prompt():
    client = FakeLlmClient(_all_status("PASS"))
    run_checklist(client, "T-0302", {"trades": 10})
    assert len(client.prompts) == 1
    assert "T-0302" in client.prompts[0]


# -- report contents ----------------------------------------------------------

def test_report_preserves_raw_response_for_the_tribute_record():
    raw = _all_status("PASS")
    client = FakeLlmClient(raw)
    report = run_checklist(client, "T-0400")
    assert report.raw_response == raw


def test_results_are_always_in_check_order():
    client = FakeLlmClient(_all_status("PASS"))
    report = run_checklist(client, "T-0401")
    assert tuple(r.check for r in report.results) == CHECKS
