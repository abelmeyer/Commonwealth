"""The Mentor loop (SPEC §10, §16 loop 3): rate-limited drafting via
mentors/, one candidate's failure never stops the batch, and a crash that IS
unexpected surfaces rather than getting silently absorbed.

``mentors/`` is real and already fully tested (tests/mentors/), so these
tests use its real ``RateLimiter``/``FakeLlmClient``/``Hypothesis`` rather
than re-faking an already-built package — only the two genuinely-unbuilt
pieces (candidate sourcing, id minting) and the trial counter/alerter are
faked here, mirroring tests/flows/test_warden.py's approach to ``lifecycle``.
"""
from __future__ import annotations

import json

import pytest

from mentors.llm import FakeLlmClient, RaisingLlmClient
from mentors.ratelimit import RateLimiter

from flows.mentor_flow import MENTOR_LOOP, MentorRunError, draft_batch, run_once
from tests.flows.fakes import (
    FakeAlerter,
    FakeCandidateSource,
    FakeIdMinter,
    FakeTrialCounter,
    fixed_clock,
)
from tests.mentors.fixtures import VALID_MECHANISM_RESPONSE, hypothesis

MODEL_NAME = "claude-sonnet-5"


def _deps(candidates, *, rate_limiter=None, responses=None, trials=37):
    return dict(
        candidate_source=FakeCandidateSource(candidates),
        llm_client=FakeLlmClient(list(responses) if responses is not None else []),
        rate_limiter=rate_limiter or RateLimiter(max_per_window=5),
        id_minter=FakeIdMinter(),
        trial_counter=FakeTrialCounter(trials),
        alerter=FakeAlerter(),
    )


def test_module_declares_its_metadata():
    assert MENTOR_LOOP.name == "mentor-hypothesis-generation"
    assert MENTOR_LOOP.schedule
    assert "nightly-qc" in MENTOR_LOOP.depends_on


def test_single_candidate_drafts_a_real_manifest_and_alerts(tmp_path):
    candidate = hypothesis()
    deps = _deps([candidate], responses=[VALID_MECHANISM_RESPONSE])

    result = draft_batch(
        deps["candidate_source"],
        deps["llm_client"],
        deps["rate_limiter"],
        deps["id_minter"],
        deps["trial_counter"],
        deps["alerter"],
        model_name=MODEL_NAME,
        output_dir=tmp_path,
        clock=fixed_clock(),
    )

    assert result.ok
    assert len(result.drafted) == 1
    tribute_id = result.drafted[0]
    assert deps["id_minter"].minted == [tribute_id]
    manifest_path = tmp_path / f"{tribute_id}.md"
    assert manifest_path.is_file()

    text = manifest_path.read_text(encoding="utf-8")
    assert "status: draft" in text
    assert "trials_at_entry: 37" in text

    assert len(deps["alerter"].sent) == 1
    assert deps["alerter"].sent[0]["severity"] == "info"
    assert tribute_id in deps["alerter"].sent[0]["message"]


def test_multiple_candidates_independently_drafted(tmp_path):
    candidates = [hypothesis(name="carry_a"), hypothesis(name="carry_b")]
    deps = _deps(candidates, responses=[VALID_MECHANISM_RESPONSE, VALID_MECHANISM_RESPONSE])

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.ok
    assert len(result.drafted) == 2
    assert len(deps["id_minter"].minted) == 2


# -- rejections are normal control flow, not failures ------------------------


def test_grammar_rejected_candidate_is_recorded_and_does_not_stop_the_batch(tmp_path):
    bad = hypothesis(universe="not_a_real_universe")
    good = hypothesis(name="carry_good")
    deps = _deps([bad, good], responses=[VALID_MECHANISM_RESPONSE])

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.ok  # a rejection is not a failure
    assert result.rejected == (bad.name,)
    assert len(result.drafted) == 1
    # rejection never wrote a file for the bad candidate
    assert sorted(p.stem for p in tmp_path.iterdir()) == [result.drafted[0]]


def test_llm_refusal_is_recorded_as_rejected_not_failed(tmp_path):
    refusal = json.dumps({"refusal": "cannot justify this pairing"})
    deps = _deps([hypothesis()], responses=[refusal])

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.ok
    assert result.rejected == (hypothesis().name,)
    assert result.drafted == ()
    assert not any(tmp_path.iterdir())


# -- rate limiting: exhausted candidates never reach the LLM ------------------


def test_rate_limit_exhausted_before_the_run_drafts_nothing(tmp_path):
    limiter = RateLimiter(max_per_window=1)
    limiter.record(fixed_clock()())  # pre-spend the only slot
    deps = _deps([hypothesis()], rate_limiter=limiter)

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.outcomes == ()
    assert deps["candidate_source"].requested_limits == []  # never even asked for a batch
    assert deps["id_minter"].minted == []


class _IgnoresLimitSource:
    """A candidate source that hands back more than it was asked for — the
    loop's own per-candidate remaining() check, not the source's cooperation,
    is what must catch the overflow."""

    def __init__(self, candidates):
        self._candidates = list(candidates)

    def next_batch(self, limit: int):
        return list(self._candidates)


def test_rate_limit_exhausted_mid_batch_marks_remaining_candidates_without_calling_the_llm(tmp_path):
    limiter = RateLimiter(max_per_window=1)
    candidates = [hypothesis(name="carry_a"), hypothesis(name="carry_b")]
    llm_client = FakeLlmClient([VALID_MECHANISM_RESPONSE])
    id_minter = FakeIdMinter()
    alerter = FakeAlerter()

    result = draft_batch(
        _IgnoresLimitSource(candidates), llm_client, limiter, id_minter, FakeTrialCounter(37), alerter,
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.ok
    assert len(result.drafted) == 1
    assert result.rate_limited == ("carry_b",)
    assert len(llm_client.prompts) == 1  # the second candidate never reached the LLM
    assert len(id_minter.minted) == 1  # nor got an id minted


# -- an unexpected error is isolated per-candidate, then surfaced by run_once --


def test_unexpected_llm_failure_is_isolated_and_recorded_as_error(tmp_path):
    candidates = [hypothesis(name="carry_a"), hypothesis(name="carry_b")]
    deps = _deps(candidates)
    deps["llm_client"] = RaisingLlmClient(RuntimeError("provider outage"))

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert not result.ok
    assert set(result.failed) == {"carry_a", "carry_b"}
    assert result.drafted == ()
    assert any(a["severity"] == "error" for a in deps["alerter"].sent)


def test_run_once_raises_after_completing_the_whole_batch(tmp_path):
    candidates = [hypothesis(name="carry_a"), hypothesis(name="carry_b")]
    deps = _deps(candidates)
    deps["llm_client"] = RaisingLlmClient(RuntimeError("provider outage"))

    with pytest.raises(MentorRunError) as excinfo:
        run_once(
            deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
            deps["id_minter"], deps["trial_counter"], deps["alerter"],
            model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
        )

    # both candidates were given a chance before the exception surfaced
    assert set(excinfo.value.result.failed) == {"carry_a", "carry_b"}
    assert len(deps["id_minter"].minted) == 2


def test_manifest_rejected_thin_mechanism_is_rejected_not_erred(tmp_path):
    thin = json.dumps({"mechanism": "Momentum works because investors underreact."})
    deps = _deps([hypothesis()], responses=[thin])

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.ok
    assert result.rejected == (hypothesis().name,)
    assert not any(tmp_path.iterdir())


def test_empty_candidate_batch_drafts_nothing_and_does_not_alert(tmp_path):
    deps = _deps([])

    result = draft_batch(
        deps["candidate_source"], deps["llm_client"], deps["rate_limiter"],
        deps["id_minter"], deps["trial_counter"], deps["alerter"],
        model_name=MODEL_NAME, output_dir=tmp_path, clock=fixed_clock(),
    )

    assert result.ok
    assert result.outcomes == ()
    assert deps["alerter"].sent == []
