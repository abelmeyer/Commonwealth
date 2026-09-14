"""The structural half of the router tier's DATA-HANDLING RULE (stated in
full in :mod:`llmclients.openai_compat_client`'s docstring): a prompt that
visibly carries a credential is refused before any byte leaves the process.

This is a cheap tripwire, not a classifier. It catches the obvious shapes —
an Anthropic key prefix, a Kalshi access header, an ``.env``-style
``SOMETHING_KEY=value`` line, a PEM private-key block — and nothing subtler.
The rule itself ("only test output, log excerpts, and draft prose") is
enforced by which call sites are wired to the cheap tier, not by this
module; the tripwire exists so the single most likely accident (a log
excerpt that happens to contain a pasted ``.env``) is a loud refusal rather
than a quiet upload to a provider that may retain or train on it.

Every pattern here is checked against the prompt AND the system text, and
the refusal names the pattern label only — never the matched text — so the
exception cannot itself leak what it refused.
"""
from __future__ import annotations

import re
from typing import Optional, Sequence, Tuple

from llmclients.errors import LlmDataHandlingError

# (label, compiled pattern). Labels are what the refusal message shows.
SECRET_PATTERNS: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    # Anthropic API keys (sk-ant-api03-..., and the test-fixture prefix).
    ("sk-ant-", re.compile(r"sk-ant-")),
    # OpenAI-style keys (sk-proj-..., sk-live-...); a bare ``sk-`` would also
    # match harmless prose, so this requires the dash-word-dash shape.
    ("sk-<vendor>-", re.compile(r"\bsk-[A-Za-z0-9]{2,}-[A-Za-z0-9]{8,}")),
    # Kalshi signed-request headers (KALSHI-ACCESS-KEY / -SIGNATURE / -TIMESTAMP).
    ("KALSHI-ACCESS", re.compile(r"KALSHI-ACCESS", re.IGNORECASE)),
    # An ``.env``-shaped assignment of anything credential-like with a
    # NON-EMPTY value: ANTHROPIC_API_KEY=..., SUPABASE_SERVICE_KEY=...,
    # RECORDER_SLACK_WEBHOOK_URL=... An empty assignment (the .env.example
    # shape, ``ANTHROPIC_API_KEY=``) is not a secret and does not match.
    (
        "<NAME>_(KEY|SECRET|TOKEN|PASSWORD|WEBHOOK_URL)=<value>",
        re.compile(r"\b[A-Z][A-Z0-9_]*(?:_KEY|_SECRET|_TOKEN|_PASSWORD|_WEBHOOK_URL)=\S+"),
    ),
    # PEM private keys.
    ("-----BEGIN ... PRIVATE KEY-----", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    # Supabase service-role / anon keys are JWTs; the header ``eyJ`` prefix
    # followed by the JWT's three dot-separated base64url segments.
    ("JWT (eyJ...)", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
)


def find_secret_pattern(text: str, patterns: Sequence[Tuple[str, "re.Pattern[str]"]] = SECRET_PATTERNS) -> Optional[str]:
    """The label of the first pattern that matches ``text``, or ``None``."""
    for label, pattern in patterns:
        if pattern.search(text):
            return label
    return None


def refuse_if_secret_shaped(prompt: str, system: str = "") -> None:
    """Raise :class:`LlmDataHandlingError` if either text trips a pattern.

    Called by :meth:`llmclients.openai_compat_client.OpenAiCompatClient.complete`
    before the API key is read and before the transport is touched, so a
    refused prompt costs nothing and reaches nothing.
    """
    for field_name, text in (("prompt", prompt), ("system", system)):
        label = find_secret_pattern(text)
        if label is not None:
            raise LlmDataHandlingError(
                f"refusing to send the {field_name} to the router tier: it contains "
                f"credential-shaped text matching {label!r}. Free-tier providers behind "
                f"the router may retain or train on inputs; only test output, log "
                f"excerpts and draft prose may go through it (llmclients.openai_compat_client)"
            )
