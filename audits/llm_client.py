"""The cheap-model client interface the checklist gauntlet step is injected with.

This module defines only the shape a caller must satisfy — it never talks to
a network itself. CLAUDE.md: LLM components have ZERO write access to
orders, allocations, or risk config, and this package never imports market
data or the locked holdout; ``LlmClient.complete`` takes a prompt string and
returns a text completion, nothing else.

Production wiring to a real cheap-tier endpoint (SPEC §17 LLM tiering)
belongs to whichever track owns that infrastructure — this package only
consumes the protocol, so tests can inject a deterministic fake instead of
ever calling a live API.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LlmClient(Protocol):
    """Anything with a ``complete(prompt) -> str`` method satisfies this."""

    def complete(self, prompt: str) -> str:
        """Return the model's raw text completion for ``prompt``.

        No contract is placed on the return value beyond "text" — it may be
        well-formed JSON, malformed JSON, a refusal, or truncated output.
        ``audits.checklist`` is responsible for treating anything but a
        clean, complete answer as fail-closed.
        """
        ...
