"""Exceptions this package raises.

Every message here is built from a status code, a reason string extracted
from the (public, non-secret) response body, or caller-supplied config —
never from request headers. The API key is never an argument to any of
these constructors, so it cannot leak through a traceback, a log handler
that prints exceptions, or a crash report (CLAUDE.md: never log secrets).
"""
from __future__ import annotations


class LlmClientError(Exception):
    """Base class for every error :mod:`llmclients` raises."""


class LlmConfigError(LlmClientError):
    """Missing or invalid configuration — e.g. ``ANTHROPIC_API_KEY`` unset.

    Raised before any network call is attempted.
    """


class LlmDisabledError(LlmClientError):
    """A live client was requested but the live-call flag is off.

    See :func:`llmclients.factory.build_client` — this is the "OFF by
    default" invariant surfacing as a loud refusal rather than a silent
    fake substitution.
    """


class LlmTransportError(LlmClientError):
    """A network or timeout failure reaching the Anthropic API.

    Always retryable up to the client's configured bound; raised to the
    caller only once retries are exhausted.
    """


class LlmHttpError(LlmClientError):
    """A non-2xx HTTP response from the Anthropic API.

    ``status`` and ``message`` are exposed separately so a caller can
    branch on the status code without parsing the exception string.
    """

    def __init__(self, status: int, message: str, *, provider: str = "Anthropic API") -> None:
        self.status = status
        self.message = message
        self.provider = provider
        super().__init__(f"{provider} returned HTTP {status}: {message}")


class LlmDataHandlingError(LlmClientError):
    """A prompt was refused BEFORE any network call because it carried
    material the router tier must never receive — see the data-handling
    rule in :mod:`llmclients.openai_compat_client` and the patterns in
    :mod:`llmclients.data_handling`.

    The message names the pattern that matched (e.g. ``sk-ant-``), never the
    matched text itself, so the refusal cannot leak what it refused.
    """


class LlmProtocolError(LlmClientError):
    """A 2xx response whose body was not the expected JSON object.

    Distinct from a malformed *model* response (an empty string, truncated
    JSON in the model's own text) — this means the Anthropic API's own
    response envelope was not parseable, which nothing in this package
    tries to repair.
    """
