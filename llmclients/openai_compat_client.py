"""The OpenAI-compatible adapter for the OmniRoute router — the cheap
tier's second implementation of the injected-client protocol shared by
``audits.llm_client``, ``mentors.llm`` and ``prosecutor.llm``:
``complete(prompt, *, system="") -> str``.

OmniRoute (github.com/diegosouzapw/OmniRoute) is an LLM router the operator
runs locally. It exposes ``POST <base>/chat/completions`` in the OpenAI
chat-completions shape and forwards to whichever provider — including
free-tier providers — its own rules pick. This module speaks that one
endpoint and nothing else. It is built by :func:`llmclients.factory.build_client`
for :attr:`~llmclients.config.ModelTier.CHEAP` ONLY, and only when
``LLMCLIENTS_ROUTER_ENABLED=true`` (docs/decisions-inbox/w1-omniroute.md).

DATA-HANDLING RULE (binding for every caller of this class)
============================================================

**Free-tier providers behind the router may retain, log, or train on what
they are sent.** Treat every prompt through this client as published.
Therefore the router tier must NEVER receive:

* ``.env`` contents or any credential — API keys, service-role keys,
  webhook URLs, passwords, signed-request headers;
* locked-holdout data, in any form, including summaries (RULES.md §1 — it
  must not be read at all, let alone sent anywhere);
* unpublished tribute results: gauntlet verdicts, holdout outcomes, live
  fills, allocations;
* Gamemaker statistics (DSR, PBO, purged-CV results) before the tribute's
  verdict is public.

What MAY go through it: test output, log excerpts, draft prose, and the
public pre-registration text of a tribute manifest (RULES.md: "public is
the pre-registration mechanism"). That is the whole of the Haiku tier's
CLAUDE.md job list — test-runner, PROGRESS drafting, log summarization,
the audit checklist over a manifest.

Enforcement has two layers. **Structural:** the MID and FRONTIER tiers can
never be built as this class — :func:`llmclients.factory.build_client`
routes them to Anthropic unconditionally, and the Prosecutor / verdict
synthesis (the code that sees results and statistics) is frontier-tier.
**Tripwire:** :meth:`OpenAiCompatClient.complete` refuses, before reading
the key or touching the transport, any prompt or system text that carries
credential-shaped material (:mod:`llmclients.data_handling`), raising
:class:`~llmclients.errors.LlmDataHandlingError`. The tripwire is a
backstop for the single most likely accident — a pasted ``.env`` inside a
log excerpt — not a substitute for the rule.

Everything else mirrors :class:`~llmclients.anthropic_client.AnthropicClient`
line for line, and for the same CLAUDE.md reasons:

* **the API key lives in the environment ONLY.** ``OMNIROUTE_API_KEY`` is
  read fresh inside every ``complete()`` call and never assigned to
  ``self``; no repr, pickle, or log line on this object can carry it.
* **nothing here repairs a malformed, refused, or truncated model
  response.** ``complete`` returns whatever text came back — an empty
  string for an empty ``choices`` list, a truncated fragment on
  ``finish_reason: "length"`` — and the caller's own fail-closed parser
  decides. Only transport-level failures raise (:mod:`llmclients.errors`).
* **LLM components get zero write access to orders, allocations, or risk
  config.** One kind of call, a text completion; no tools, no callbacks.
* **OFF by default.** Construction never opens a socket; only ``complete``
  does, through the injected transport. The env-gated "may this even be
  built" decision lives in :mod:`llmclients.factory`.
* **every call lands in the ledger** with ``provider="omniroute"`` and the
  router-side model name. A model with no sticker rate in
  :mod:`llmclients.pricing` is recorded with cost ``unknown`` — never
  ``0.0000`` — because a free-tier call whose true cost nobody looked up
  must not read as free (honest-empty doctrine).
"""
from __future__ import annotations

import json
import os
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from llmclients.config import DEFAULT_LEDGER_DIR, ModelTier, OpenAiCompatClientConfig
from llmclients.data_handling import refuse_if_secret_shaped
from llmclients.errors import LlmConfigError, LlmHttpError, LlmProtocolError, LlmTransportError
from llmclients.ledger import record_usage
from llmclients.pricing import has_price, estimate_cost_usd
from llmclients.transport import Transport, urllib_transport

PROVIDER = "omniroute"
_API_KEY_ENV_VAR = "OMNIROUTE_API_KEY"
_PROVIDER_LABEL = "OmniRoute router"
_RETRYABLE_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504})
_BACKOFF_BASE_SECONDS = 1.0


def _read_api_key() -> str:
    """Read the router key fresh from the environment for this one call —
    the same discipline as :func:`llmclients.anthropic_client._read_api_key`."""
    key = os.environ.get(_API_KEY_ENV_VAR, "")
    if not key:
        raise LlmConfigError(f"{_API_KEY_ENV_VAR} is not set")
    return key


def _extract_text(payload: Mapping[str, Any]) -> str:
    """The first choice's message text, as-is.

    OpenAI-compatible servers return ``choices[0].message.content`` as a
    string; a few return a list of ``{"type": "text", "text": ...}`` parts.
    Both are handled. An empty ``choices`` list, a null content, or any
    other shape becomes an empty string — not repaired, not defaulted — for
    the caller's fail-closed parser to reject.
    """
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "".join(parts)
    return ""


def _extract_error_message(body: bytes) -> str:
    """Best-effort human-readable reason from an OpenAI-style error envelope."""
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "(no parseable error body)"
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"][:300]
    if isinstance(error, str):
        return error[:300]
    return "(no error message in body)"


def _parse_json_body(body: bytes) -> Dict[str, Any]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise LlmProtocolError(f"{_PROVIDER_LABEL} returned a non-JSON 200 response") from None
    if not isinstance(payload, dict):
        raise LlmProtocolError(f"{_PROVIDER_LABEL} returned a JSON response that was not an object")
    return payload


class OpenAiCompatClient:
    """A real ``/chat/completions`` adapter for the OmniRoute router.

    The model is whatever ``OMNIROUTE_MODEL`` names — the router's own
    alias or a ``provider/model`` id — and is also what the ledger row
    records. ``tier`` is recorded alongside it and is CHEAP unless a test
    says otherwise; the factory never builds this class for any other tier.
    """

    def __init__(
        self,
        config: Optional[OpenAiCompatClientConfig] = None,
        *,
        tier: ModelTier = ModelTier.CHEAP,
        transport: Optional[Transport] = None,
        sleep: Optional[Callable[[float], None]] = None,
        clock: Callable[[], date] = date.today,
        ledger_dir: Optional["str | Path"] = None,
    ) -> None:
        self._config = config or OpenAiCompatClientConfig()
        if not self._config.base_url:
            raise LlmConfigError("OMNIROUTE_BASE_URL is not set")
        if not self._config.model:
            raise LlmConfigError("OMNIROUTE_MODEL is not set")
        self._tier = tier
        self._model = self._config.model
        self._url = self._config.chat_completions_url()
        self._transport: Transport = transport or urllib_transport
        self._sleep = sleep or time.sleep
        self._clock = clock
        self._ledger_dir = Path(ledger_dir) if ledger_dir is not None else DEFAULT_LEDGER_DIR

    def __repr__(self) -> str:
        # The key is never stored on self, so there is nothing here to redact.
        return f"OpenAiCompatClient(model={self._model!r}, tier={self._tier.value!r}, url={self._url!r})"

    def complete(self, prompt: str, *, system: str = "") -> str:
        """One ``/chat/completions`` call; returns the model's raw text.

        Order matters: the data-handling tripwire runs FIRST, before the key
        is read and before any transport call, so a refused prompt costs
        nothing and reaches nothing.
        """
        refuse_if_secret_shaped(prompt, system)
        api_key = _read_api_key()
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        body: Dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._config.max_tokens,
            "messages": messages,
        }
        payload = self._send_with_retries(api_key, json.dumps(body).encode("utf-8"))
        text = _extract_text(payload)
        self._record_spend(payload)
        return text

    def _send_with_retries(self, api_key: str, body: bytes) -> Dict[str, Any]:
        headers = {
            "authorization": f"Bearer {api_key}",
            "content-type": "application/json",
        }
        attempts = self._config.max_retries + 1
        last_error: BaseException = LlmTransportError("no attempt was made")
        for attempt in range(attempts):
            try:
                response = self._transport(self._url, body, headers, self._config.timeout_seconds)
            except LlmTransportError as exc:
                last_error = exc
            else:
                if response.status == 200:
                    return _parse_json_body(response.body)
                error = LlmHttpError(
                    response.status, _extract_error_message(response.body), provider=_PROVIDER_LABEL
                )
                if response.status not in _RETRYABLE_STATUSES:
                    raise error
                last_error = error
            if attempt + 1 < attempts:
                self._sleep(_BACKOFF_BASE_SECONDS * (2**attempt))
        raise last_error

    def _record_spend(self, payload: Mapping[str, Any]) -> None:
        usage = payload.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        input_tokens = _token_count(usage.get("prompt_tokens"))
        output_tokens = _token_count(usage.get("completion_tokens"))
        # Unlike the Anthropic adapter, a zero/absent usage block still
        # writes a row: a call through a free-tier provider whose usage
        # accounting is missing is precisely the call whose cost is unknown,
        # and an unrecorded call reads as free.
        cost: Optional[Decimal]
        if has_price(self._model):
            cost = estimate_cost_usd(self._model, input_tokens, output_tokens)
        else:
            cost = None
        try:
            record_usage(
                ledger_dir=self._ledger_dir,
                on_date=self._clock(),
                model=self._model,
                tier=self._tier,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                provider=PROVIDER,
            )
        except OSError:
            # Spend tracking must never take down an already-successful
            # completion — a lost ledger line is recoverable, a discarded
            # audit or draft is not.
            pass


def _token_count(value: Any) -> int:
    """A usage value as an int, or 0 when the router sent nothing usable.

    Coerces defensively (the red-team's R3d finding against the Anthropic
    adapter: a non-numeric usage value must not destroy a paid-for answer).
    """
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return max(value, 0)
    if isinstance(value, float):
        return max(int(value), 0)
    if isinstance(value, str):
        try:
            return max(int(value), 0)
        except ValueError:
            return 0
    return 0
