"""Deterministic transport fakes. Every test in this suite injects one of
these instead of ``llmclients.transport.urllib_transport`` — nothing here
ever opens a socket.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from llmclients.errors import LlmTransportError
from llmclients.transport import TransportResponse


def anthropic_message_body(text: str, *, input_tokens: int = 10, output_tokens: int = 20, stop_reason: str = "end_turn") -> bytes:
    """A well-formed ``/v1/messages`` 200 response body carrying ``text``."""
    payload = {
        "id": "msg_fake",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": stop_reason,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }
    return json.dumps(payload).encode("utf-8")


def anthropic_error_body(message: str = "boom") -> bytes:
    return json.dumps({"type": "error", "error": {"type": "api_error", "message": message}}).encode("utf-8")


def openai_chat_body(
    text: "str | Sequence[str] | None",
    *,
    prompt_tokens: Any = 10,
    completion_tokens: Any = 20,
    finish_reason: str = "stop",
    usage: bool = True,
) -> bytes:
    """A well-formed OpenAI ``/chat/completions`` 200 body carrying ``text``.

    ``text=None`` yields an empty ``choices`` list (the router-side analogue
    of a pre-output refusal); a sequence yields the content-parts shape some
    OpenAI-compatible servers emit; ``usage=False`` omits the usage block.
    """
    if text is None:
        choices = []
    else:
        content: Any = text if isinstance(text, str) else [{"type": "text", "text": part} for part in text]
        choices = [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]
    payload: Dict[str, Any] = {"id": "chatcmpl-fake", "object": "chat.completion", "model": "fake", "choices": choices}
    if usage:
        payload["usage"] = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
    return json.dumps(payload).encode("utf-8")


def openai_error_body(message: str = "boom") -> bytes:
    return json.dumps({"error": {"message": message, "type": "invalid_request_error"}}).encode("utf-8")


@dataclass
class RecordedRequest:
    url: str
    body: Dict[str, Any]
    headers: Mapping[str, str]
    timeout: float


@dataclass
class ScriptedTransport:
    """Replays queued :class:`TransportResponse` objects (or exceptions) in
    order, one per call. Records every request it was given so a test can
    assert on what was actually sent — including that the API key never
    leaks anywhere but the ``x-api-key`` header.

    Exhausting the queue raises ``AssertionError`` — an under-scripted fake
    should fail the test loudly, not silently return something nobody
    asked for (same rationale as ``mentors.llm.FakeLlmClient``).
    """

    responses: Sequence["TransportResponse | BaseException"] = field(default_factory=tuple)
    requests: List[RecordedRequest] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._queue = list(self.responses)

    def __call__(self, url: str, data: bytes, headers: Mapping[str, str], timeout: float) -> TransportResponse:
        self.requests.append(
            RecordedRequest(url=url, body=json.loads(data.decode("utf-8")), headers=dict(headers), timeout=timeout)
        )
        if not self._queue:
            raise AssertionError("ScriptedTransport queue exhausted — under-scripted test")
        outcome = self._queue.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def always_transport_error(message: str = "connection refused") -> Callable[..., TransportResponse]:
    """A transport that always raises :class:`LlmTransportError`."""

    def _transport(url: str, data: bytes, headers: Mapping[str, str], timeout: float) -> TransportResponse:
        raise LlmTransportError(message)

    return _transport
