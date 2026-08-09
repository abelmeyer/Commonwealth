"""The real adapter's behavior, entirely against ``ScriptedTransport`` — no
test in this file (or anywhere in ``tests/llmclients``) ever calls
``llmclients.transport.urllib_transport``.

The claims under test, matching the track charter line for line:
* same injected-client protocol as the fakes ``audits``/``mentors``/``prosecutor`` ship;
* model comes from tier via config;
* the key is read from the environment only, at call time, never stored,
  never logged, and never appears in a repr or an exception;
* a hard timeout and bounded retries around the transport;
* a malformed/refused/truncated response is handed to the caller as-is,
  never repaired.
"""
from __future__ import annotations

import tempfile
from datetime import date

import pytest

from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier
from llmclients.errors import LlmConfigError, LlmHttpError, LlmProtocolError, LlmTransportError
from llmclients.transport import TransportResponse

from tests.llmclients.fakes import (
    ScriptedTransport,
    always_transport_error,
    anthropic_error_body,
    anthropic_message_body,
)

FAKE_KEY = "sk-ant-fake-test-key-do-not-use-1234567890"


def _config(**overrides) -> AnthropicClientConfig:
    return AnthropicClientConfig(_env_file=None, **overrides)


def _client(tier=ModelTier.CHEAP, *, transport, sleeps=None, ledger_dir=None, clock=None, **config_overrides):
    # Never defaults to the real ledger_dir (ledger/ in the repo, per
    # AnthropicClientConfig): every client this helper builds gets its own
    # throwaway temp directory unless a test explicitly passes one, so no
    # test in this suite can ever write to a real, git-tracked file.
    resolved_ledger_dir = ledger_dir if ledger_dir is not None else tempfile.mkdtemp(prefix="llmclients-test-ledger-")
    return AnthropicClient(
        tier,
        config=_config(**config_overrides),
        transport=transport,
        sleep=(sleeps.append if sleeps is not None else (lambda seconds: None)),
        clock=clock or (lambda: date(2026, 8, 9)),
        ledger_dir=resolved_ledger_dir,
    )


# --- protocol shape and model tiering ----------------------------------------


def test_complete_takes_no_api_key_argument():
    import inspect

    params = inspect.signature(AnthropicClient.__init__).parameters
    assert "api_key" not in params
    assert "key" not in params


def test_satisfies_the_audits_llm_client_protocol(monkeypatch):
    from audits.llm_client import LlmClient as AuditsLlmClient

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("PASS"))])
    client = _client(transport=transport)
    assert isinstance(client, AuditsLlmClient)
    assert client.complete("prompt") == "PASS"


def test_model_selected_by_tier(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    for tier, expected_model in (
        (ModelTier.CHEAP, "claude-haiku-4-5"),
        (ModelTier.MID, "claude-sonnet-5"),
        (ModelTier.FRONTIER, "claude-opus-5"),
    ):
        transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("ok"))])
        client = _client(tier, transport=transport)
        client.complete("hello")
        assert transport.requests[0].body["model"] == expected_model


def test_request_carries_prompt_system_and_max_tokens(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("ok"))])
    client = _client(transport=transport, max_tokens=777)
    client.complete("the prompt", system="the system prompt")
    sent = transport.requests[0].body
    assert sent["messages"] == [{"role": "user", "content": "the prompt"}]
    assert sent["system"] == "the system prompt"
    assert sent["max_tokens"] == 777


def test_empty_system_is_omitted_from_the_request(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("ok"))])
    client = _client(transport=transport)
    client.complete("the prompt")
    assert "system" not in transport.requests[0].body


# --- the key: environment-only, call-time, never stored, never logged -------


def test_key_read_from_environment_at_call_time(monkeypatch):
    transport = ScriptedTransport(
        [
            TransportResponse(200, anthropic_message_body("first")),
            TransportResponse(200, anthropic_message_body("second")),
        ]
    )
    client = _client(transport=transport)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-one")
    client.complete("prompt one")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-two")
    client.complete("prompt two")

    assert transport.requests[0].headers["x-api-key"] == "key-one"
    assert transport.requests[1].headers["x-api-key"] == "key-two"


def test_missing_key_raises_before_any_transport_call(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    transport = ScriptedTransport([])
    client = _client(transport=transport)
    with pytest.raises(LlmConfigError):
        client.complete("prompt")
    assert transport.requests == []


def test_key_never_stored_on_the_client_object(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    # A stateless transport, deliberately not ScriptedTransport: that fake
    # records every request (headers included) so other tests in this file
    # can assert on what was sent — which would make this test flag the
    # *fake's* bookkeeping instead of the client's. The invariant here is
    # about what AnthropicClient itself assigns to self, not what a caller
    # or test double chooses to remember on the client's behalf.
    def transport(url, data, headers, timeout):
        return TransportResponse(200, anthropic_message_body("ok"))

    client = _client(transport=transport)
    client.complete("prompt")
    for name, value in vars(client).items():
        assert FAKE_KEY not in repr(value), f"key leaked into client.{name}"


def test_repr_never_contains_the_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("ok"))])
    client = _client(transport=transport)
    client.complete("prompt")
    assert FAKE_KEY not in repr(client)
    assert FAKE_KEY not in str(client)


def test_http_error_message_never_contains_the_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(401, anthropic_error_body("invalid x-api-key"))])
    client = _client(transport=transport)
    with pytest.raises(LlmHttpError) as excinfo:
        client.complete("prompt")
    assert FAKE_KEY not in str(excinfo.value)


# --- malformed / refused / truncated responses surface, never repaired ------


def test_refusal_with_empty_content_returns_empty_string(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport(
        [TransportResponse(200, anthropic_message_body("", stop_reason="refusal"))]
    )
    client = _client(transport=transport)
    assert client.complete("prompt") == ""


def test_truncated_json_is_returned_verbatim_not_repaired(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    truncated = '{"mechanism": "who pays us, and w'  # cut mid-string, invalid JSON
    transport = ScriptedTransport(
        [TransportResponse(200, anthropic_message_body(truncated, stop_reason="max_tokens"))]
    )
    client = _client(transport=transport)
    assert client.complete("prompt") == truncated


def test_non_json_200_body_raises_rather_than_guessing(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, b"not json at all")])
    client = _client(transport=transport)
    with pytest.raises(LlmProtocolError):
        client.complete("prompt")


def test_malformed_response_flows_through_to_the_audits_checklist_fail_closed(monkeypatch):
    """End-to-end proof, using the real audits.checklist parser: a truncated
    model response comes back from AnthropicClient exactly as
    audits.checklist expects a malformed answer to look — every check reads
    NOT_RUN, never a silent PASS."""
    from audits.checklist import CheckStatus, run_checklist

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("{not valid json"))])
    client = _client(transport=transport)

    report = run_checklist(client, "tribute-1", {"note": "test"})
    assert report.passed is False
    assert all(result.status == CheckStatus.NOT_RUN for result in report.results)


# --- retries and timeouts ----------------------------------------------------


def test_retries_a_transient_transport_error_then_succeeds(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport(
        [
            LlmTransportError("connection reset"),
            TransportResponse(200, anthropic_message_body("recovered")),
        ]
    )
    sleeps = []
    client = _client(transport=transport, sleeps=sleeps, max_retries=2)
    assert client.complete("prompt") == "recovered"
    assert len(transport.requests) == 2
    assert sleeps == [1.0]  # one backoff sleep between the two attempts


def test_retries_429_and_5xx(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport(
        [
            TransportResponse(429, anthropic_error_body("rate limited")),
            TransportResponse(503, anthropic_error_body("overloaded")),
            TransportResponse(200, anthropic_message_body("finally")),
        ]
    )
    client = _client(transport=transport, max_retries=2)
    assert client.complete("prompt") == "finally"
    assert len(transport.requests) == 3


def test_exhausting_retries_raises_the_last_error(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = always_transport_error("persistent network failure")
    calls = []

    def counting_transport(url, data, headers, timeout):
        calls.append(1)
        return transport(url, data, headers, timeout)

    client = _client(transport=counting_transport, max_retries=2)
    with pytest.raises(LlmTransportError):
        client.complete("prompt")
    assert len(calls) == 3  # initial attempt + 2 retries


def test_non_retryable_4xx_raises_immediately_without_retry(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(400, anthropic_error_body("bad request"))])
    client = _client(transport=transport, max_retries=3)
    with pytest.raises(LlmHttpError) as excinfo:
        client.complete("prompt")
    assert excinfo.value.status == 400
    assert len(transport.requests) == 1


def test_timeout_is_passed_through_to_the_transport(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("ok"))])
    client = _client(transport=transport, timeout_seconds=5.5)
    client.complete("prompt")
    assert transport.requests[0].timeout == 5.5


# --- spend recording ----------------------------------------------------------


def test_successful_completion_records_spend_to_the_ledger(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport(
        [TransportResponse(200, anthropic_message_body("ok", input_tokens=1000, output_tokens=500))]
    )
    client = _client(transport=transport, ledger_dir=tmp_path, clock=lambda: date(2026, 8, 9))
    client.complete("prompt")
    ledger_file = tmp_path / "2026-08.md"
    assert ledger_file.exists()
    text = ledger_file.read_text(encoding="utf-8")
    assert "| 2026-08-09 | llm_api |" in text
    assert "claude-haiku-4-5" in text


def test_zero_usage_records_no_ledger_row(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    transport = ScriptedTransport(
        [TransportResponse(200, anthropic_message_body("", input_tokens=0, output_tokens=0, stop_reason="refusal"))]
    )
    client = _client(transport=transport, ledger_dir=tmp_path)
    client.complete("prompt")
    assert not (tmp_path / "2026-08.md").exists()


def test_ledger_write_failure_does_not_break_a_successful_completion(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    unwritable = tmp_path / "not_a_directory"
    unwritable.write_text("occupying this path with a file, not a dir", encoding="utf-8")
    transport = ScriptedTransport([TransportResponse(200, anthropic_message_body("ok"))])
    client = _client(transport=transport, ledger_dir=unwritable)
    assert client.complete("prompt") == "ok"
