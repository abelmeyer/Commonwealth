"""llmclients — the real Anthropic-API adapter for the three LLM-shaped
packages (``audits``, ``mentors``, ``prosecutor``), all of which take an
injected ``complete(prompt, *, system="") -> str`` client and ship only
fakes (docs/parallel-tracks.md Track BD).

This package owns the one real implementation of that protocol. It is
inert by default: importing it makes no network call, and constructing
:class:`AnthropicClient` directly still makes no call until ``complete`` is
invoked — and even then only through whichever transport was injected.
Production wiring (deciding that a given call site should get a live
client instead of a fake) goes through :func:`build_client`, which refuses
unless ``LLMCLIENTS_LIVE_ENABLED=true`` — off in every test and in CI.

CLAUDE.md invariants this package is built to: LLM components get zero
write access to orders, allocations, or risk config (this package makes
exactly one kind of call — a text completion — and nothing else); secrets
live in the environment only, never in code, never logged.
"""
from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier
from llmclients.errors import (
    LlmClientError,
    LlmConfigError,
    LlmDisabledError,
    LlmHttpError,
    LlmProtocolError,
    LlmTransportError,
)
from llmclients.factory import build_client, is_live_enabled
from llmclients.transport import Transport, TransportResponse

__all__ = [
    "AnthropicClient",
    "AnthropicClientConfig",
    "ModelTier",
    "LlmClientError",
    "LlmConfigError",
    "LlmDisabledError",
    "LlmHttpError",
    "LlmProtocolError",
    "LlmTransportError",
    "Transport",
    "TransportResponse",
    "build_client",
    "is_live_enabled",
]
