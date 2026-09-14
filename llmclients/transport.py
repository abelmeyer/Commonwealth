"""The HTTP seam :class:`~llmclients.anthropic_client.AnthropicClient` and
:class:`~llmclients.openai_compat_client.OpenAiCompatClient` call
through — a plain callable, so every test in ``tests/llmclients`` can inject
a deterministic fake and never touch a socket (mirrors
``cornucopia.kalshi.client.Fetch`` and ``cornucopia.recorder.alerts`` — the
repo's existing convention for outbound HTTP via stdlib ``urllib`` rather
than adding a dependency such as ``requests``/``httpx``, D-031's reasoning
extended here).

:func:`urllib_transport` is the only function in this package that ever
opens a real connection, and nothing in ``tests/llmclients`` calls it.
"""
from __future__ import annotations

import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Mapping

from llmclients.errors import LlmTransportError


@dataclass(frozen=True)
class TransportResponse:
    """The bare minimum a transport hands back: a status code and a body.

    Deliberately not a full HTTP-client response object — the adapter only
    ever needs these two fields, and a narrow shape is easy to fake.
    """

    status: int
    body: bytes


# (url, body, headers, timeout_seconds) -> TransportResponse. Raises
# LlmTransportError for anything that never produced an HTTP response at all
# (DNS failure, connection refused, timeout) — an HTTP error response (4xx,
# 5xx) is a normal TransportResponse, not an exception, so the retry logic
# in AnthropicClient can inspect its status.
Transport = Callable[[str, bytes, Mapping[str, str], float], TransportResponse]


def urllib_transport(url: str, data: bytes, headers: Mapping[str, str], timeout: float) -> TransportResponse:
    """Default transport: a single POST via the standard library."""
    request = urllib.request.Request(url, data=data, headers=dict(headers), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # pragma: no cover - network
            return TransportResponse(status=response.status, body=response.read())
    except urllib.error.HTTPError as exc:  # pragma: no cover - network
        return TransportResponse(status=exc.code, body=exc.read())
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:  # pragma: no cover - network
        # exc carries only a connection-level reason (e.g. "Connection
        # refused", a gaierror) — never the request headers, so the API key
        # cannot reach this message.
        raise LlmTransportError(f"transport error calling {url}: {exc}") from None
