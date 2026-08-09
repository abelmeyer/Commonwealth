"""The Mentors — hypothesis grammar to DRAFT tribute manifest (SPEC §10, §7).

    from mentors import Hypothesis, RateLimiter, FakeLlmClient, draft_tribute

    hypothesis = Hypothesis(
        name="funding_carry_xs_v3", signal_family="carry", universe="top100_perps",
        horizon="8h", conditioning_variable="funding_percentile", sizing_scheme="vol_target_10pct",
        predicted_sign="positive", entry_rules="...", exit_rules="...",
        kill_criteria=[{"dsr_below": 0.0}],
    )
    result = draft_tribute(
        hypothesis, llm_client=FakeLlmClient(['{"mechanism": "..."}']),
        rate_limiter=RateLimiter(max_per_window=5), model_name="claude-sonnet-5",
        tribute_id="T-0100", trials_at_entry=37, output_dir="drafts/",
        created=date.today(), now=datetime.now(),
    )

Three invariants hold this package together, all provable from its source
and proved in ``tests/mentors/test_no_registration.py``:

**A Mentor drafts; it never registers.** Nothing here imports
``cornucopia.trials`` (the MLflow trial counter) or ``intake.registrar``
(the Supabase write path). ``draft_tribute`` writes a markdown file and
returns — status is hardcoded to ``"draft"``, and no code path in this
package can produce any other status or reach a database.

**No mechanism, no manifest.** The mechanism paragraph is drafted by an
injected LLM and then re-validated by ``tools.lint_manifests`` — the same
schema gate ``intake`` applies — before any file is written. A malformed
response, a refusal, or a mechanism too thin to be a real economic argument
all raise (``mentors.errors``) instead of producing a file.

**Rate-limited by construction.** ``RateLimiter.record()`` is the first
thing ``draft_tribute`` calls, before the grammar check or the LLM — SPEC
§10's "max K submissions/week" cap applies to every attempt, not just
successful ones, which is what stops grammar-mining.

**No reach.** The one outbound seam is ``LlmClient.complete(prompt) -> str``,
injected by the caller (CLAUDE.md: LLM components have zero write access to
orders, allocations or risk config). This package opens no network
connection, imports no LLM SDK, and never constructs a real client — that
wiring, like the trial-counter snapshot and the tribute ID, is the caller's.
"""
from mentors.draft import DraftResult, build_frontmatter, draft_tribute, render_manifest
from mentors.errors import (
    GrammarRejected,
    LlmRefusal,
    LlmResponseRejected,
    MalformedLlmResponse,
    ManifestRejected,
    MentorError,
    RateLimitExceeded,
)
from mentors.grammar import (
    Hypothesis,
    SIZING_SCHEMES,
    UNIVERSE_DISTRICTS,
    assign_family_district,
    validate_hypothesis,
)
from mentors.llm import FakeLlmClient, LlmClient, RaisingLlmClient, mechanism_prompt, parse_mechanism_response
from mentors.ratelimit import RateLimiter

__all__ = [
    "DraftResult",
    "FakeLlmClient",
    "GrammarRejected",
    "Hypothesis",
    "LlmClient",
    "LlmRefusal",
    "LlmResponseRejected",
    "MalformedLlmResponse",
    "ManifestRejected",
    "MentorError",
    "RaisingLlmClient",
    "RateLimitExceeded",
    "RateLimiter",
    "SIZING_SCHEMES",
    "UNIVERSE_DISTRICTS",
    "assign_family_district",
    "build_frontmatter",
    "draft_tribute",
    "mechanism_prompt",
    "parse_mechanism_response",
    "render_manifest",
    "validate_hypothesis",
]
