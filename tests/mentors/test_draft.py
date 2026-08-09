"""mentors.draft — hypothesis -> DRAFT tribute manifest, end to end.

Every failure mode is checked for the same thing: no manifest file is ever
written when the pipeline rejects the draft. A partially-written manifest
would be worse than an exception — CLAUDE.md's "no mechanism, no entry" is
only as real as the code path that enforces it before disk I/O.
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.lint_manifests import parse_frontmatter, validate_manifest  # noqa: E402

from mentors.draft import build_frontmatter, draft_tribute, render_manifest  # noqa: E402
from mentors.errors import (  # noqa: E402
    GrammarRejected,
    LlmRefusal,
    MalformedLlmResponse,
    ManifestRejected,
    RateLimitExceeded,
)
from mentors.llm import FakeLlmClient  # noqa: E402
from mentors.ratelimit import RateLimiter  # noqa: E402

from tests.mentors.fixtures import (  # noqa: E402
    FIXED_CREATED,
    FIXED_NOW,
    VALID_MECHANISM,
    VALID_MECHANISM_RESPONSE,
    hypothesis,
)


def _draft(tmp_path, *, responses=None, rate_limiter=None, **overrides):
    kwargs = dict(
        hypothesis=hypothesis(),
        llm_client=FakeLlmClient(list(responses) if responses is not None else [VALID_MECHANISM_RESPONSE]),
        rate_limiter=rate_limiter or RateLimiter(max_per_window=5),
        model_name="claude-sonnet-5",
        tribute_id="T-0100",
        trials_at_entry=37,
        output_dir=tmp_path,
        created=FIXED_CREATED,
        now=FIXED_NOW,
    )
    kwargs.update(overrides)
    return draft_tribute(**kwargs)


def _no_files_written(tmp_path) -> bool:
    return not any(tmp_path.iterdir())


# --- the happy path, and that its output is a REAL valid manifest -------------


def test_successful_draft_writes_a_manifest_that_passes_the_shared_linter(tmp_path):
    result = _draft(tmp_path)

    assert result.manifest_path == tmp_path / "T-0100.md"
    assert result.manifest_path.is_file()

    text = result.manifest_path.read_text(encoding="utf-8")
    data = parse_frontmatter(text)
    assert validate_manifest(data) == []  # the exact gate intake applies


def test_successful_draft_is_always_status_draft(tmp_path):
    result = _draft(tmp_path)
    assert result.frontmatter["status"] == "draft"


def test_successful_draft_author_is_tagged_mentor(tmp_path):
    result = _draft(tmp_path, model_name="claude-sonnet-5")
    assert result.frontmatter["author"] == "mentor:claude-sonnet-5"


def test_successful_draft_holdout_period_is_locked(tmp_path):
    result = _draft(tmp_path)
    assert result.frontmatter["holdout_period"] == "LOCKED"


def test_successful_draft_capacity_estimate_is_null_pending_the_arena(tmp_path):
    result = _draft(tmp_path)
    assert result.frontmatter["capacity_estimate_usd"] is None


def test_successful_draft_family_district_match_the_hypothesis_grammar(tmp_path):
    result = _draft(tmp_path)
    assert result.frontmatter["family"] == "carry"
    assert result.frontmatter["district"] == "D1"  # top100_perps -> D1


def test_successful_draft_carries_the_caller_supplied_trials_at_entry_verbatim(tmp_path):
    """This package never computes this number — proof it passes through
    unchanged, not recomputed or defaulted."""
    result = _draft(tmp_path, trials_at_entry=999)
    assert result.frontmatter["trials_at_entry"] == 999


# --- malformed response: fails loudly, no manifest -----------------------------


def test_malformed_llm_response_fails_loudly_and_writes_nothing(tmp_path):
    with pytest.raises(MalformedLlmResponse):
        _draft(tmp_path, responses=["this is not json"])
    assert _no_files_written(tmp_path)


def test_llm_response_missing_mechanism_key_fails_loudly_and_writes_nothing(tmp_path):
    with pytest.raises(MalformedLlmResponse):
        _draft(tmp_path, responses=['{"notes": "forgot the field"}'])
    assert _no_files_written(tmp_path)


# --- refusal: fails loudly, no manifest ----------------------------------------


def test_llm_refusal_fails_loudly_and_writes_nothing(tmp_path):
    with pytest.raises(LlmRefusal) as excinfo:
        _draft(tmp_path, responses=['{"refusal": "cannot justify a mechanism for this pairing"}'])
    assert "cannot justify" in str(excinfo.value)
    assert _no_files_written(tmp_path)


# --- mechanism present but too thin: fails loudly via the shared linter, no manifest --


def test_draft_missing_a_real_mechanism_paragraph_fails_loudly_and_writes_nothing(tmp_path):
    """The LLM returns a well-formed response with a *non-empty* mechanism
    key, but the paragraph itself is a placeholder-length one-liner — the
    exact case CLAUDE.md calls out: no mechanism, no entry. This must be
    caught by re-validation against tools.lint_manifests, not accepted
    because the JSON shape was fine."""
    thin_response = '{"mechanism": "Momentum works because investors underreact."}'
    with pytest.raises(ManifestRejected) as excinfo:
        _draft(tmp_path, responses=[thin_response])
    assert any("mechanism" in e for e in excinfo.value.errors)
    assert _no_files_written(tmp_path)


def test_draft_with_the_unfilled_template_placeholder_mechanism_fails_loudly(tmp_path):
    import json

    placeholder = (
        "One-paragraph economic mechanism: who pays us and why they keep doing it. "
        "REQUIRED. No mechanism, no entry."
    )
    with pytest.raises(ManifestRejected):
        _draft(tmp_path, responses=[json.dumps({"mechanism": placeholder})])
    assert _no_files_written(tmp_path)


# --- grammar rejection happens before any LLM call -----------------------------


def test_bad_hypothesis_is_rejected_before_the_llm_is_ever_called(tmp_path):
    client = FakeLlmClient([VALID_MECHANISM_RESPONSE])
    with pytest.raises(GrammarRejected):
        draft_tribute(
            hypothesis=hypothesis(universe="not_a_real_universe"),
            llm_client=client,
            rate_limiter=RateLimiter(max_per_window=5),
            model_name="claude-sonnet-5",
            tribute_id="T-0101",
            trials_at_entry=1,
            output_dir=tmp_path,
            created=FIXED_CREATED,
            now=FIXED_NOW,
        )
    assert client.prompts == []  # never called
    assert _no_files_written(tmp_path)


# --- rate limiting: enforced first, and applies to failed attempts too --------


def test_rate_limit_exhausted_blocks_further_drafts(tmp_path):
    limiter = RateLimiter(max_per_window=1)
    _draft(tmp_path, rate_limiter=limiter, tribute_id="T-0100")
    with pytest.raises(RateLimitExceeded):
        _draft(tmp_path, rate_limiter=limiter, tribute_id="T-0101")
    # only the first draft's file exists
    assert sorted(p.name for p in tmp_path.iterdir()) == ["T-0100.md"]


def test_rate_limit_is_spent_even_by_an_attempt_that_goes_on_to_fail(tmp_path):
    """A submission counts against the weekly cap the moment it is
    attempted (module docstring) — a caller cannot dodge the limit by
    sending hypotheses that are guaranteed to fail downstream."""
    limiter = RateLimiter(max_per_window=1)
    with pytest.raises(MalformedLlmResponse):
        _draft(tmp_path, rate_limiter=limiter, responses=["not json"], tribute_id="T-0100")
    with pytest.raises(RateLimitExceeded):
        _draft(tmp_path, rate_limiter=limiter, tribute_id="T-0101")


def test_rate_limit_check_precedes_grammar_validation():
    """Even a hypothesis that would fail the grammar still spends a slot —
    the rate limiter is the very first gate."""
    limiter = RateLimiter(max_per_window=1)
    limiter.record(FIXED_NOW)
    with pytest.raises(RateLimitExceeded):
        draft_tribute(
            hypothesis=hypothesis(universe="garbage"),
            llm_client=FakeLlmClient([VALID_MECHANISM_RESPONSE]),
            rate_limiter=limiter,
            model_name="claude-sonnet-5",
            tribute_id="T-0102",
            trials_at_entry=1,
            output_dir="/nonexistent-should-never-be-touched",
            created=FIXED_CREATED,
            now=FIXED_NOW + timedelta(hours=1),
        )


# --- build_frontmatter / render_manifest as pure functions ---------------------


def test_build_frontmatter_is_pure_and_inspectable():
    fm = build_frontmatter(
        hypothesis(),
        tribute_id="T-0200",
        mechanism=VALID_MECHANISM,
        model_name="claude-sonnet-5",
        trials_at_entry=5,
        created=FIXED_CREATED,
    )
    assert fm["id"] == "T-0200"
    assert fm["mechanism"] == VALID_MECHANISM
    assert validate_manifest(fm) == []


def test_render_manifest_round_trips_through_the_shared_parser():
    fm = build_frontmatter(
        hypothesis(),
        tribute_id="T-0200",
        mechanism=VALID_MECHANISM,
        model_name="claude-sonnet-5",
        trials_at_entry=5,
        created=FIXED_CREATED,
    )
    text = render_manifest(fm, notes="drafted for review")
    assert "drafted for review" in text
    assert parse_frontmatter(text) == fm
