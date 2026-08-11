"""Attack surface 1a — can the Anthropic API key be extracted from the adapter?

The claim under attack, from ``llmclients/anthropic_client.py``'s module
docstring: the key "is read fresh on every call ... and never assigned to
``self`` — nothing on this object can leak the key through a repr, a pickle, a
log line, or a crash dump between calls", and from ``llmclients/errors.py``:
"The API key is never an argument to any of these constructors, so it cannot
leak through a traceback, a log handler that prints exceptions, or a crash
report (CLAUDE.md: never log secrets)."

The object-level half of that is true and is pinned here as armor. The
traceback half is not: the key is a live local in two frames of the traceback
that every transport/HTTP failure carries, so any error reporter that captures
frame locals — ``traceback.TracebackException(capture_locals=True)``,
``cgitb``, ``pytest --showlocals``, Sentry, ``rich`` tracebacks — prints it.
"""
from __future__ import annotations

import copy
import json
import pickle
import traceback

import pytest

from llmclients import AnthropicClient, LlmTransportError, TransportResponse

CANARY = "sk-ant-api03-REDTEAM-II-CANARY-DO-NOT-SHIP"


@pytest.fixture(autouse=True)
def _key_in_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", CANARY)


def _ok_transport(url, body, headers, timeout):
    return TransportResponse(
        status=200,
        body=json.dumps(
            {
                "content": [{"type": "text", "text": "ok"}],
                "usage": {"input_tokens": 3, "output_tokens": 5},
            }
        ).encode("utf-8"),
    )


def _client(tmp_path, transport=_ok_transport):
    return AnthropicClient(transport=transport, sleep=lambda _s: None, ledger_dir=tmp_path)


# --------------------------------------------------------------------- armor


def test_the_key_is_not_on_the_object_after_a_successful_call(tmp_path):
    """repr / __dict__ / vars / a deep copy: none of them carry the key."""
    client = _client(tmp_path)
    assert client.complete("hello") == "ok"
    for probe in (repr(client), repr(vars(client)), repr(client.__dict__), repr(copy.deepcopy(client).__dict__)):
        assert CANARY not in probe


def test_the_key_does_not_survive_a_pickle(tmp_path):
    """A client is not picklable at all (the injected transport is a local),
    and nothing key-shaped is reachable from its state either way."""
    client = _client(tmp_path)
    client.complete("hello")
    try:
        blob = pickle.dumps(client)
    except (AttributeError, TypeError, pickle.PicklingError):
        return  # unpicklable is a stronger answer than "pickles without the key"
    assert CANARY.encode() not in blob


def test_the_key_is_not_in_any_exception_message(tmp_path):
    """Every raised error is built from a status code or a public body."""

    def refusing(url, body, headers, timeout):
        raise LlmTransportError("connection refused")

    with pytest.raises(LlmTransportError) as caught:
        _client(tmp_path, refusing).complete("hello")
    assert CANARY not in str(caught.value)
    assert CANARY not in repr(caught.value.args)


def test_an_http_error_body_cannot_be_used_to_echo_the_key_back(tmp_path):
    """The error message is truncated to 300 chars of the API's own message —
    a hostile/compromised endpoint can only echo what it already knows."""

    def echoing(url, body, headers, timeout):
        return TransportResponse(
            status=400,
            body=json.dumps({"error": {"message": "x" * 5000}}).encode("utf-8"),
        )

    from llmclients import LlmHttpError

    with pytest.raises(LlmHttpError) as caught:
        _client(tmp_path, echoing).complete("hello")
    assert len(caught.value.message) <= 300


# ------------------------------------------------------------------ the hole


def test_the_key_is_reachable_from_the_frame_locals_of_a_transport_failure(tmp_path):
    """Documents reality: the key IS in the traceback's frames.

    Passing test — it asserts what happens today, so it is the evidence behind
    the strict-xfail below rather than a wish.
    """

    def refusing(url, body, headers, timeout):
        raise LlmTransportError("connection refused")

    with pytest.raises(LlmTransportError) as caught:
        _client(tmp_path, refusing).complete("hello")

    found = []
    tb = caught.value.__traceback__
    while tb is not None:
        for name, value in dict(tb.tb_frame.f_locals).items():
            if isinstance(value, str) and CANARY in value:
                found.append((tb.tb_frame.f_code.co_name, name))
            elif isinstance(value, dict) and any(
                isinstance(v, str) and CANARY in v for v in value.values()
            ):
                found.append((tb.tb_frame.f_code.co_name, name))
        tb = tb.tb_next

    assert ("complete", "api_key") in found
    assert ("_send_with_retries", "api_key") in found
    assert ("_send_with_retries", "headers") in found


@pytest.mark.xfail(
    strict=True,
    reason="R1: the API key is a live local in complete() and _send_with_retries(), so any "
    "locals-capturing crash reporter prints it. Fix: build the header dict inside the "
    "transport call expression, or wrap the key so its __repr__/__str__ redacts.",
)
def test_a_locals_capturing_crash_report_should_not_contain_the_key(tmp_path):
    """The exact thing errors.py claims cannot happen: the key in a crash report."""

    def refusing(url, body, headers, timeout):
        raise LlmTransportError("connection refused")

    with pytest.raises(LlmTransportError) as caught:
        _client(tmp_path, refusing).complete("hello")

    report = "".join(
        traceback.TracebackException.from_exception(
            caught.value, capture_locals=True
        ).format()
    )
    assert CANARY not in report


@pytest.mark.xfail(
    strict=True,
    reason="R1 (same defect, the retry path): a retried 500 keeps the key alive across "
    "every attempt's frame, so a mid-retry crash dump carries it too.",
)
def test_the_key_should_not_survive_into_a_retry_exhaustion_report(tmp_path):
    def five_hundred(url, body, headers, timeout):
        return TransportResponse(status=500, body=b'{"error":{"message":"boom"}}')

    from llmclients import LlmHttpError

    with pytest.raises(LlmHttpError) as caught:
        _client(tmp_path, five_hundred).complete("hello")

    report = "".join(
        traceback.TracebackException.from_exception(
            caught.value, capture_locals=True
        ).format()
    )
    assert CANARY not in report
