"""The single gate between "an AnthropicClient exists" and "a live API call
can happen" (docs/parallel-tracks.md Track BD: OFF by default everywhere —
nothing constructs a live client unless an env flag is set, and CI never
sets it).

``llmclients`` ships the adapter; wiring it into ``audits``/``mentors``/
``prosecutor`` call sites belongs to whichever track owns that production
decision (SPEC §17 / D-014 — this track owns only ``llmclients/`` and
``tests/llmclients/``). A future caller that wants a live client should go
through :func:`build_client` rather than constructing
:class:`~llmclients.anthropic_client.AnthropicClient` directly, so the
opt-in flag is enforced in exactly one place.
"""
from __future__ import annotations

from typing import Optional

from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier
from llmclients.errors import LlmDisabledError


def is_live_enabled(config: Optional[AnthropicClientConfig] = None) -> bool:
    """True only if the live-call flag (``LLMCLIENTS_LIVE_ENABLED``) is set."""
    return (config or AnthropicClientConfig()).live_enabled


def build_client(
    tier: ModelTier = ModelTier.CHEAP,
    *,
    config: Optional[AnthropicClientConfig] = None,
) -> AnthropicClient:
    """The real client, or a loud refusal if the live flag isn't set.

    Raises :class:`~llmclients.errors.LlmDisabledError` rather than
    silently returning a fake — a caller that reaches this function wants a
    live client and needs to know explicitly when it can't have one, not
    receive an object that quietly behaves like something else.
    """
    resolved_config = config or AnthropicClientConfig()
    if not resolved_config.live_enabled:
        raise LlmDisabledError(
            "live Anthropic API calls are disabled (set LLMCLIENTS_LIVE_ENABLED=true "
            "to enable); llmclients ships no client-construction path that bypasses this"
        )
    return AnthropicClient(tier, config=resolved_config)
