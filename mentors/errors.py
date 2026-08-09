"""Mentor exceptions. Every rejection is loud: raise with the reason, never a
silent skip or a partially-written manifest (same pattern as
``intake.errors.IntakeRejected``)."""
from __future__ import annotations

from typing import Sequence


class MentorError(Exception):
    """Base class for every way a draft can fail to become a manifest."""


class GrammarRejected(MentorError):
    """A hypothesis does not conform to the SPEC §10 grammar.

    Carries every violation found, not just the first, so the caller sees
    the whole problem in one round trip.
    """

    def __init__(self, errors: Sequence[str]):
        self.errors = list(errors)
        joined = "; ".join(self.errors) if self.errors else "(no errors given)"
        super().__init__(f"hypothesis rejected by the grammar: {joined}")


class LlmResponseRejected(MentorError):
    """Base class for a Mentor LLM response that cannot become a draft."""


class MalformedLlmResponse(LlmResponseRejected):
    """The model's response was not the expected shape (bad JSON, missing
    or empty ``mechanism``). Never guessed at or patched — rejected."""

    def __init__(self, reason: str, raw: str = ""):
        self.reason = reason
        self.raw = raw
        super().__init__(f"malformed Mentor LLM response: {reason}")


class LlmRefusal(LlmResponseRejected):
    """The model declined to draft. A refusal is data, not noise — it is
    surfaced to the caller verbatim, never silently retried or papered over."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(f"Mentor LLM refused: {reason}")


class ManifestRejected(MentorError):
    """The assembled draft failed ``tools.lint_manifests`` — the same gate
    ``intake`` applies before registration. Includes the case CLAUDE.md
    calls out by name: a draft with no mechanism paragraph, or one too thin
    to be a real economic argument, is rejected here and no file is written.
    """

    def __init__(self, errors: Sequence[str]):
        self.errors = list(errors)
        joined = "; ".join(self.errors) if self.errors else "(no errors given)"
        super().__init__(f"draft manifest rejected: {joined}")


class RateLimitExceeded(MentorError):
    """The Mentor loop's weekly submission cap (SPEC §10) is already spent.

    Prevents grammar-mining: an unlimited Mentor could paper over a weak
    hypothesis by resubmitting variations until one looks good, silently
    inflating the trial count. This raises before the LLM is ever called or
    any file is touched.
    """

    def __init__(self, max_per_window: int, window_days: int, retry_after_seconds: float):
        self.max_per_window = max_per_window
        self.window_days = window_days
        self.retry_after_seconds = retry_after_seconds
        super().__init__(
            f"rate limit exceeded: {max_per_window} submissions per {window_days}-day window "
            f"already used; retry in {retry_after_seconds:.0f}s"
        )
