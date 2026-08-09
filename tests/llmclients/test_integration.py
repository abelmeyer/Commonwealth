"""The central claim of this track: ``AnthropicClient`` is not just an
isolated unit that satisfies a protocol on paper — it is a drop-in
replacement for the fakes ``audits``, ``mentors`` and ``prosecutor``
already inject, exercised here through each package's own real production
code path (``audits.checklist.run_checklist``, ``mentors.draft.draft_tribute``,
``prosecutor.llm.parse_llm_charges``). Every network hop is a
``ScriptedTransport`` fake; nothing here reaches the real Anthropic API.

A test that only checked ``isinstance(client, SomeProtocol)`` could pass
while the adapter still returned the wrong shape of text for a real
caller's parser to accept — these tests would fail if that were true, since
they run the caller's actual parsing code, not a re-implementation of it.
"""
from __future__ import annotations

import json
import tempfile
from datetime import date, datetime

import pytest

from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier
from llmclients.transport import TransportResponse

from tests.llmclients.fakes import ScriptedTransport, anthropic_message_body

FAKE_KEY = "sk-ant-fake-integration-key"


def _client(transport, **config_overrides) -> AnthropicClient:
    # A throwaway temp directory for spend recording — never the real
    # ledger/ (see the identical note in test_anthropic_client.py's _client).
    return AnthropicClient(
        ModelTier.CHEAP,
        config=AnthropicClientConfig(_env_file=None, **config_overrides),
        transport=transport,
        sleep=lambda seconds: None,
        clock=lambda: date(2026, 8, 9),
        ledger_dir=tempfile.mkdtemp(prefix="llmclients-test-ledger-"),
    )


# --- audits: the cheap-tier checklist gauntlet -------------------------------


def test_audits_checklist_accepts_a_well_formed_response(monkeypatch):
    from audits.checklist import CHECKS, CheckStatus, run_checklist

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    verdict = {check: {"status": "PASS", "detail": "clean"} for check in CHECKS}
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body(json.dumps(verdict)))])
    client = _client(transport)

    report = run_checklist(client, "tribute-42", {"mechanism": "who pays us and why"})

    assert report.passed is True
    assert all(result.status == CheckStatus.PASS for result in report.results)


def test_audits_checklist_fails_closed_on_a_refusal(monkeypatch):
    from audits.checklist import CheckStatus, run_checklist

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport(
        [TransportResponse(200, anthropic_message_body("", stop_reason="refusal"))]
    )
    client = _client(transport)

    report = run_checklist(client, "tribute-42", {})

    assert report.passed is False
    assert all(result.status == CheckStatus.NOT_RUN for result in report.results)
    assert report.parse_error is not None


# --- mentors: drafting a mechanism paragraph ---------------------------------


def _hypothesis():
    from mentors.grammar import Hypothesis

    return Hypothesis(
        name="funding_carry_xs_v3",
        signal_family="carry",
        universe="top100_perps",
        horizon="8h",
        conditioning_variable="funding_rate_percentile",
        sizing_scheme="vol_target_10pct",
        predicted_sign="positive",
        entry_rules="funding_rate > 90th pctile of trailing 30d",
        exit_rules="funding_rate < 50th pctile OR 8h elapsed",
        kill_criteria=({"dsr_below": 0.0}, {"pbo_above": 0.5}, {"live_dd_pct": 8}),
    )


def test_mentors_draft_tribute_with_a_well_formed_mechanism(monkeypatch, tmp_path):
    from mentors.draft import draft_tribute
    from mentors.ratelimit import RateLimiter

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    mechanism = (
        "Funding-rate carry: levered long speculators dominate perp open interest, "
        "so shorts are paid to absorb that imbalance. They keep paying because "
        "leveraged directional exposure is worth more to them than the funding "
        "cost, and the structural demand for leverage does not mean-revert on "
        "the horizon we trade. We are the counterparty supplying that leverage."
    )
    transport = ScriptedTransport(
        [TransportResponse(200, anthropic_message_body(json.dumps({"mechanism": mechanism})))]
    )
    client = _client(transport)

    result = draft_tribute(
        _hypothesis(),
        llm_client=client,
        rate_limiter=RateLimiter(max_per_window=5),
        model_name="claude-haiku-4-5",
        tribute_id="T-0001",
        trials_at_entry=0,
        output_dir=tmp_path,
        created=date(2026, 8, 9),
        now=datetime(2026, 8, 9, 6, 0, 0),
    )

    assert result.manifest_path.exists()
    assert result.frontmatter["mechanism"] == mechanism
    # The request that reached the transport carried the real drafting
    # prompt built by mentors.llm.mechanism_prompt — proving the adapter's
    # `system=""` default is compatible with mentors' call site, which
    # always passes `system=""` explicitly (mentors/draft.py).
    assert "HYPOTHESIS funding_carry_xs_v3" in transport.requests[0].body["messages"][0]["content"]


def test_mentors_draft_tribute_surfaces_a_refusal_without_writing_anything(monkeypatch, tmp_path):
    from mentors.draft import draft_tribute
    from mentors.errors import LlmRefusal
    from mentors.ratelimit import RateLimiter

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    refusal_body = json.dumps({"refusal": "hypothesis has no honest mechanism"})
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body(refusal_body))])
    client = _client(transport)

    with pytest.raises(LlmRefusal):
        draft_tribute(
            _hypothesis(),
            llm_client=client,
            rate_limiter=RateLimiter(max_per_window=5),
            model_name="claude-haiku-4-5",
            tribute_id="T-0002",
            trials_at_entry=0,
            output_dir=tmp_path,
            created=date(2026, 8, 9),
            now=datetime(2026, 8, 9, 6, 0, 0),
        )
    assert list(tmp_path.glob("*.md")) == []


# --- prosecutor: LLM-supplied charges, validated against the dossier --------


def _dossier():
    from prosecutor.dossier import GauntletReport, TributeDossier

    return TributeDossier(
        tribute_id="T-0003",
        manifest={"name": "T-0003", "mechanism": "who pays, and why they keep paying"},
        gauntlet=GauntletReport(n_trades=12),
    )


def test_prosecutor_llm_charges_survive_dossier_validation(monkeypatch):
    from prosecutor.llm import parse_llm_charges, prosecution_prompt

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    dossier = _dossier()
    charge_response = json.dumps(
        {
            "charges": [
                {
                    "code": "TOO_FEW_TRADES",
                    "persona": "statistician",
                    "severity": "material",
                    "claim": "12 trades cannot support the statistical claim",
                    "reasoning": "n_trades is far below any reasonable significance threshold",
                    "citations": [{"source": "gauntlet.n_trades", "note": "reported trade count"}],
                }
            ]
        }
    )
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body(charge_response))])
    client = _client(transport)

    raw_response = client.complete(prosecution_prompt(dossier, ()), system="prosecutor system prompt")
    charges, dropped = parse_llm_charges(raw_response, dossier)

    assert len(charges) == 1
    assert charges[0].code == "TOO_FEW_TRADES"
    assert dropped == ()


def test_prosecutor_llm_charge_citing_evidence_outside_the_dossier_is_dropped(monkeypatch):
    from prosecutor.llm import parse_llm_charges, prosecution_prompt

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    dossier = _dossier()
    invented_response = json.dumps(
        {
            "charges": [
                {
                    "code": "INVENTED_CHARGE",
                    "persona": "statistician",
                    "severity": "material",
                    "claim": "the holdout period shows negative returns",
                    "reasoning": "the model made this up",
                    "citations": [{"source": "gauntlet.holdout_returns", "note": "not in the dossier"}],
                }
            ]
        }
    )
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body(invented_response))])
    client = _client(transport)

    raw_response = client.complete(prosecution_prompt(dossier, ()), system="prosecutor system prompt")
    charges, dropped = parse_llm_charges(raw_response, dossier)

    assert charges == ()
    assert len(dropped) == 1
    assert "not in the dossier" in dropped[0].reason
