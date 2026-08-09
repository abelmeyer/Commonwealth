"""The real Anthropic-API adapter, conforming to the injected-client
protocol shared by ``audits.llm_client``, ``mentors.llm`` and
``prosecutor.llm``: ``complete(prompt, *, system="") -> str`` (audits'
protocol omits ``system`` entirely; a keyword-only parameter with a default
satisfies both shapes at once).

CLAUDE.md hard safety invariants this module is built around:

* **the API key lives in the environment ONLY.** The constructor takes no
  key argument; :meth:`AnthropicClient.complete` reads ``ANTHROPIC_API_KEY``
  fresh on every call via :func:`_read_api_key` and never assigns it to
  ``self`` — nothing on this object can leak the key through a repr, a
  pickle, a log line, or a crash dump between calls. No method on this class
  logs it either.
* **nothing here repairs a malformed, refused, or truncated model
  response.** ``complete`` returns whatever text the API gave back —
  including an empty string on a pre-output refusal, or a truncated JSON
  fragment on ``stop_reason: "max_tokens"`` — and lets the caller's own
  fail-closed parsing (``audits.checklist._parse_response``,
  ``mentors.llm.parse_mechanism_response``,
  ``prosecutor.llm.parse_llm_charges``) decide what that means. Only a
  transport-level failure (network, timeout, a non-2xx status, an
  unparseable API envelope, a missing key) raises here — see
  :mod:`llmclients.errors`.
* **LLM components get zero write access to orders, allocations, or risk
  config.** This adapter makes exactly one kind of call — a text
  completion — and has no other capability: no tools, no callbacks, no
  handles, matching the ``LlmClient`` protocols it implements.
* **OFF by default.** Constructing this class does not itself call the
  network — it only does that inside ``complete()``, using whichever
  transport was injected (the stdlib one by default). The env-gated "should
  a live client even be built" decision lives in
  :mod:`llmclients.factory`, not here; every test in ``tests/llmclients``
  injects a fake transport, so none of them ever reaches
  :func:`llmclients.transport.urllib_transport`.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

from llmclients.config import AnthropicClientConfig, ModelTier
from llmclients.errors import LlmConfigError, LlmHttpError, LlmProtocolError, LlmTransportError
from llmclients.ledger import record_usage
from llmclients.pricing import estimate_cost_usd
from llmclients.transport import Transport, urllib_transport

_API_VERSION = "2023-06-01"
_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
_API_KEY_ENV_VAR = "ANTHROPIC_API_KEY"
_RETRYABLE_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504})
_BACKOFF_BASE_SECONDS = 1.0


def _read_api_key() -> str:
    """Read the key fresh from the environment for this one call.

    Never cached on an object, never returned to a caller beyond the header
    dict built and discarded inside :meth:`AnthropicClient._send_with_retries`.
    """
    key = os.environ.get(_API_KEY_ENV_VAR, "")
    if not key:
        raise LlmConfigError(f"{_API_KEY_ENV_VAR} is not set")
    return key


def _extract_text(payload: Mapping[str, Any]) -> str:
    """Whatever text the model produced, concatenated as-is.

    Empty ``content`` (a pre-output refusal) becomes an empty string — not
    repaired, not defaulted. The caller's own parser is responsible for
    treating an empty or malformed string as fail-closed, exactly as it
    already does for the fakes shipped in ``audits``/``mentors``/``prosecutor``.
    """
    content = payload.get("content")
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


def _extract_error_message(body: bytes) -> str:
    """Best-effort human-readable reason from an Anthropic error envelope."""
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "(no parseable error body)"
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"][:300]
    return "(no error message in body)"


def _parse_json_body(body: bytes) -> Dict[str, Any]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise LlmProtocolError("Anthropic API returned a non-JSON 200 response") from None
    if not isinstance(payload, dict):
        raise LlmProtocolError("Anthropic API returned a JSON response that was not an object")
    return payload


class AnthropicClient:
    """A real ``/v1/messages`` adapter. Model comes from ``tier`` via config
    (SPEC §17 tiering — cheap tier serves the audits checklist and Mentor
    mechanism drafts)."""

    def __init__(
        self,
        tier: ModelTier = ModelTier.CHEAP,
        *,
        config: Optional[AnthropicClientConfig] = None,
        transport: Optional[Transport] = None,
        sleep: Optional[Callable[[float], None]] = None,
        clock: Callable[[], date] = date.today,
        ledger_dir: Optional["str | Path"] = None,
    ) -> None:
        self._tier = tier
        self._config = config or AnthropicClientConfig()
        self._model = self._config.model_for(tier)
        self._transport: Transport = transport or urllib_transport
        self._sleep = sleep or time.sleep
        self._clock = clock
        self._ledger_dir = Path(ledger_dir) if ledger_dir is not None else self._config.ledger_dir

    def __repr__(self) -> str:
        # Deliberately excludes anything reachable from the API key: the key
        # is never stored on self, so there is nothing here to redact.
        return f"AnthropicClient(model={self._model!r}, tier={self._tier.value!r})"

    def complete(self, prompt: str, *, system: str = "") -> str:
        """One ``/v1/messages`` call; returns the model's raw text.

        Reads the API key from the environment at the top of this call and
        lets it go out of scope with the call — the only place the key
        exists is the local variable and the one header dict built from it.
        """
        api_key = _read_api_key()
        body: Dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._config.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            body["system"] = system
        payload = self._send_with_retries(api_key, json.dumps(body).encode("utf-8"))
        text = _extract_text(payload)
        self._record_spend(payload)
        return text

    def _send_with_retries(self, api_key: str, body: bytes) -> Dict[str, Any]:
        headers = {
            "x-api-key": api_key,
            "anthropic-version": _API_VERSION,
            "content-type": "application/json",
        }
        attempts = self._config.max_retries + 1
        last_error: BaseException = LlmTransportError("no attempt was made")
        for attempt in range(attempts):
            try:
                response = self._transport(_MESSAGES_URL, body, headers, self._config.timeout_seconds)
            except LlmTransportError as exc:
                last_error = exc
            else:
                if response.status == 200:
                    return _parse_json_body(response.body)
                error = LlmHttpError(response.status, _extract_error_message(response.body))
                if response.status not in _RETRYABLE_STATUSES:
                    raise error
                last_error = error
            if attempt + 1 < attempts:
                self._sleep(_BACKOFF_BASE_SECONDS * (2**attempt))
        raise last_error

    def _record_spend(self, payload: Mapping[str, Any]) -> None:
        usage = payload.get("usage")
        if not isinstance(usage, dict):
            return
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        if input_tokens == 0 and output_tokens == 0:
            return
        cost = estimate_cost_usd(self._model, input_tokens, output_tokens)
        try:
            record_usage(
                ledger_dir=self._ledger_dir,
                on_date=self._clock(),
                model=self._model,
                tier=self._tier,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
            )
        except OSError:
            # Spend tracking must never take down an already-successful
            # completion — a lost ledger line is recoverable, a discarded
            # tribute audit or prosecution is not.
            pass
