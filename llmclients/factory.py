"""The single gate between "a live client exists" and "a live API call can
happen" (docs/parallel-tracks.md Track BD: OFF by default everywhere —
nothing constructs a live client unless an env flag is set, and CI never
sets it).

``llmclients`` ships the adapters; wiring them into ``audits``/``mentors``/
``prosecutor`` call sites belongs to whichever track owns that production
decision (SPEC §17 / D-014 — this track owns only ``llmclients/`` and
``tests/llmclients/``). A future caller that wants a live client should go
through :func:`build_client` rather than constructing a client class
directly, so the opt-in flags are enforced in exactly one place.

Two flags, two gates (docs/decisions-inbox/w1-omniroute.md):

* ``LLMCLIENTS_LIVE_ENABLED`` — may this process make ANY live LLM call.
  Off: :func:`build_client` raises :class:`LlmDisabledError` for every tier.
* ``LLMCLIENTS_ROUTER_ENABLED`` — may the CHEAP tier go through the
  OmniRoute router instead of Anthropic. Off: every tier is Anthropic,
  exactly as before the router existed. On: CHEAP is an
  :class:`~llmclients.openai_compat_client.OpenAiCompatClient`; MID and
  FRONTIER stay Anthropic, unconditionally — see that module's
  DATA-HANDLING RULE for why the split is by tier and not by a flag.

Router enabled but misconfigured (a missing ``OMNIROUTE_*`` variable) is a
loud :class:`LlmConfigError` naming the variable — never a silent fallback
to Anthropic. The operator turning the router on is stretching a budget; a
fallback would spend it without saying so.
"""
from __future__ import annotations

import os
from typing import Optional, Union

from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier, OpenAiCompatClientConfig
from llmclients.errors import LlmConfigError, LlmDisabledError
from llmclients.openai_compat_client import OpenAiCompatClient

# The one tier that may leave the Anthropic API. Not configurable on purpose.
ROUTED_TIERS = frozenset({ModelTier.CHEAP})

_ROUTER_KEY_ENV_VAR = "OMNIROUTE_API_KEY"

LiveClient = Union[AnthropicClient, OpenAiCompatClient]


def is_live_enabled(config: Optional[AnthropicClientConfig] = None) -> bool:
    """True only if the live-call flag (``LLMCLIENTS_LIVE_ENABLED``) is set."""
    return (config or AnthropicClientConfig()).live_enabled


def is_router_enabled(config: Optional[AnthropicClientConfig] = None) -> bool:
    """True only if the router flag (``LLMCLIENTS_ROUTER_ENABLED``) is set."""
    return (config or AnthropicClientConfig()).router_enabled


def _require_router_config(router_config: OpenAiCompatClientConfig) -> None:
    """Refuse, naming the missing variable, rather than guess or fall back.

    The key is checked for PRESENCE only and discarded — it is read again,
    fresh, inside every ``complete()`` call and never held on an object.
    """
    missing = []
    if not router_config.base_url:
        missing.append("OMNIROUTE_BASE_URL")
    if not router_config.model:
        missing.append("OMNIROUTE_MODEL")
    if not os.environ.get(_ROUTER_KEY_ENV_VAR, ""):
        missing.append(_ROUTER_KEY_ENV_VAR)
    if missing:
        raise LlmConfigError(
            "LLMCLIENTS_ROUTER_ENABLED is true but the router is not configured: "
            + ", ".join(f"{name} is not set" for name in missing)
            + ". Set it, or set LLMCLIENTS_ROUTER_ENABLED=false — llmclients never falls "
            "back to Anthropic silently for a tier the operator routed elsewhere"
        )


def build_router_client(
    *,
    config: Optional[AnthropicClientConfig] = None,
    router_config: Optional[OpenAiCompatClientConfig] = None,
) -> OpenAiCompatClient:
    """The router client, or a loud refusal if the router flag isn't set.

    Mirrors :func:`build_client`'s disabled path: :class:`LlmDisabledError`
    when ``LLMCLIENTS_ROUTER_ENABLED`` is false, :class:`LlmConfigError`
    naming the variable when it is true but an ``OMNIROUTE_*`` setting is
    missing. Always the CHEAP tier — this class is never built for another.
    """
    resolved_config = config or AnthropicClientConfig()
    if not resolved_config.router_enabled:
        raise LlmDisabledError(
            "the OmniRoute router is disabled (set LLMCLIENTS_ROUTER_ENABLED=true to route "
            "the cheap tier through it); llmclients ships no router-construction path that "
            "bypasses this"
        )
    resolved_router_config = router_config or OpenAiCompatClientConfig()
    _require_router_config(resolved_router_config)
    return OpenAiCompatClient(
        resolved_router_config,
        tier=ModelTier.CHEAP,
        ledger_dir=resolved_config.ledger_dir,
    )


def build_client(
    tier: ModelTier = ModelTier.CHEAP,
    *,
    config: Optional[AnthropicClientConfig] = None,
    router_config: Optional[OpenAiCompatClientConfig] = None,
) -> LiveClient:
    """The real client for ``tier``, or a loud refusal if the live flag isn't set.

    Raises :class:`~llmclients.errors.LlmDisabledError` rather than
    silently returning a fake — a caller that reaches this function wants a
    live client and needs to know explicitly when it can't have one, not
    receive an object that quietly behaves like something else.

    Routing: with the router flag on, ``tier in ROUTED_TIERS`` (CHEAP only)
    is built as the OmniRoute client; every other tier, and every tier with
    the flag off, is the Anthropic client unchanged.
    """
    resolved_config = config or AnthropicClientConfig()
    if not resolved_config.live_enabled:
        raise LlmDisabledError(
            "live LLM API calls are disabled (set LLMCLIENTS_LIVE_ENABLED=true "
            "to enable); llmclients ships no client-construction path that bypasses this"
        )
    if resolved_config.router_enabled and tier in ROUTED_TIERS:
        return build_router_client(config=resolved_config, router_config=router_config)
    return AnthropicClient(tier, config=resolved_config)
