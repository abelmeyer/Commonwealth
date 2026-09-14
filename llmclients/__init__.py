"""llmclients — the real Anthropic-API adapter for the three LLM-shaped
packages (``audits``, ``mentors``, ``prosecutor``), all of which take an
injected ``complete(prompt, *, system="") -> str`` client and ship only
fakes (docs/parallel-tracks.md Track BD).

This package owns the real implementations of that protocol:
:class:`AnthropicClient` for every tier, and — for the CHEAP tier only, when
``LLMCLIENTS_ROUTER_ENABLED=true`` — :class:`OpenAiCompatClient`, which
speaks to the operator's OmniRoute router (see that module's DATA-HANDLING
RULE before wiring anything to it). Both are inert by default: importing
this package makes no network call, and constructing either class directly
still makes no call until ``complete`` is invoked — and even then only
through whichever transport was injected. Production wiring (deciding that
a given call site should get a live client instead of a fake) goes through
:func:`build_client`, which refuses unless ``LLMCLIENTS_LIVE_ENABLED=true``
— off in every test and in CI.

CLAUDE.md invariants this package is built to: LLM components get zero
write access to orders, allocations, or risk config (this package makes
exactly one kind of call — a text completion — and nothing else); secrets
live in the environment only, never in code, never logged.
"""
from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier, OpenAiCompatClientConfig
from llmclients.errors import (
    LlmClientError,
    LlmConfigError,
    LlmDataHandlingError,
    LlmDisabledError,
    LlmHttpError,
    LlmProtocolError,
    LlmTransportError,
)
from llmclients.factory import build_client, build_router_client, is_live_enabled, is_router_enabled
from llmclients.openai_compat_client import OpenAiCompatClient
from llmclients.transport import Transport, TransportResponse

__all__ = [
    "AnthropicClient",
    "AnthropicClientConfig",
    "OpenAiCompatClient",
    "OpenAiCompatClientConfig",
    "ModelTier",
    "LlmClientError",
    "LlmConfigError",
    "LlmDataHandlingError",
    "LlmDisabledError",
    "LlmHttpError",
    "LlmProtocolError",
    "LlmTransportError",
    "Transport",
    "TransportResponse",
    "build_client",
    "build_router_client",
    "is_live_enabled",
    "is_router_enabled",
]
