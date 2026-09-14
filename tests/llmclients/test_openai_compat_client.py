"""The OmniRoute router adapter, entirely against ``ScriptedTransport`` — no
test here ever calls ``llmclients.transport.urllib_transport``.

The claims under test, matching the Round 16 W1 charter line for line:
* same injected-client protocol as ``AnthropicClient`` (``complete(prompt, *, system="")``);
* the OpenAI chat-completions request/response shape, spoken to ``OMNIROUTE_BASE_URL``;
* the key is read from ``OMNIROUTE_API_KEY`` at call time, never stored, never in a repr
  or an exception;
* bounded retries and a hard timeout, as the Anthropic adapter has;
* a malformed/empty/truncated response is handed back as-is, never repaired;
* EVERY call lands in the ledger with ``provider="omniroute"``, and an unpriced model is
  recorded as ``unknown`` — never ``0.0000``;
* the DATA-HANDLING tripwire: credential-shaped prompt text is refused before the key is
  read and before the transport is touched.
"""
from __future__ import annotations

import tempfile
from datetime import date
from decimal import Decimal

import pytest

from bursar.parser import parse_ledger_dir
from llmclients.config import ModelTier, OpenAiCompatClientConfig
from llmclients.errors import (
    LlmConfigError,
    LlmDataHandlingError,
    LlmHttpError,
    LlmProtocolError,
    LlmTransportError,
)
from llmclients.openai_compat_client import OpenAiCompatClient
from llmclients.transport import TransportResponse

from tests.llmclients.fakes import (
    ScriptedTransport,
    always_transport_error,
    openai_chat_body,
    openai_error_body,
)

FAKE_ROUTER_KEY = "omniroute-fake-test-key-do-not-use-0987654321"
BASE_URL = "http://127.0.0.1:20128/v1"
UNPRICED_MODEL = "free-tier/some-open-model"


def _config(**overrides) -> OpenAiCompatClientConfig:
    overrides.setdefault("base_url", BASE_URL)
    overrides.setdefault("model", UNPRICED_MODEL)
    return OpenAiCompatClientConfig(_env_file=None, **overrides)


def _client(*, transport, sleeps=None, ledger_dir=None, clock=None, tier=ModelTier.CHEAP, **config_overrides):
    # Never defaults to the real ledger_dir (see test_anthropic_client.py's
    # _client and conftest.py): every client gets its own temp directory.
    resolved_ledger_dir = ledger_dir if ledger_dir is not None else tempfile.mkdtemp(prefix="llmclients-test-ledger-")
    return OpenAiCompatClient(
        _config(**config_overrides),
        tier=tier,
        transport=transport,
        sleep=(sleeps.append if sleeps is not None else (lambda seconds: None)),
        clock=clock or (lambda: date(2026, 9, 14)),
        ledger_dir=resolved_ledger_dir,
    )


@pytest.fixture(autouse=True)
def _router_key(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_API_KEY", FAKE_ROUTER_KEY)


# --- protocol shape and the request that is actually sent -------------------


def test_complete_takes_no_api_key_argument():
    import inspect

    params = inspect.signature(OpenAiCompatClient.__init__).parameters
    assert "api_key" not in params
    assert "key" not in params


def test_satisfies_the_audits_llm_client_protocol():
    from audits.llm_client import LlmClient as AuditsLlmClient

    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("PASS"))])
    client = _client(transport=transport)
    assert isinstance(client, AuditsLlmClient)
    assert client.complete("prompt") == "PASS"


def test_posts_to_chat_completions_under_the_configured_base_url():
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok"))])
    client = _client(transport=transport, base_url="http://router.local:1234/v1/")
    client.complete("hello")
    assert transport.requests[0].url == "http://router.local:1234/v1/chat/completions"


def test_request_is_openai_chat_shaped_with_system_as_a_system_message():
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok"))])
    client = _client(transport=transport, max_tokens=321)
    client.complete("the prompt", system="the system prompt")
    sent = transport.requests[0].body
    assert sent["model"] == UNPRICED_MODEL
    assert sent["max_tokens"] == 321
    assert sent["messages"] == [
        {"role": "system", "content": "the system prompt"},
        {"role": "user", "content": "the prompt"},
    ]
    assert transport.requests[0].headers["content-type"] == "application/json"


def test_empty_system_sends_only_the_user_message():
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok"))])
    client = _client(transport=transport)
    client.complete("the prompt")
    assert transport.requests[0].body["messages"] == [{"role": "user", "content": "the prompt"}]


def test_construction_refuses_a_missing_base_url_or_model():
    with pytest.raises(LlmConfigError, match="OMNIROUTE_BASE_URL"):
        OpenAiCompatClient(OpenAiCompatClientConfig(_env_file=None, base_url="", model="m"), ledger_dir=tempfile.mkdtemp())
    with pytest.raises(LlmConfigError, match="OMNIROUTE_MODEL"):
        OpenAiCompatClient(OpenAiCompatClientConfig(_env_file=None, base_url=BASE_URL, model=""), ledger_dir=tempfile.mkdtemp())


# --- the key: environment-only, call-time, never stored, never logged -------


def test_key_is_sent_as_a_bearer_token_read_at_call_time(monkeypatch):
    transport = ScriptedTransport(
        [
            TransportResponse(200, openai_chat_body("first")),
            TransportResponse(200, openai_chat_body("second")),
        ]
    )
    client = _client(transport=transport)
    monkeypatch.setenv("OMNIROUTE_API_KEY", "key-one")
    client.complete("prompt one")
    monkeypatch.setenv("OMNIROUTE_API_KEY", "key-two")
    client.complete("prompt two")
    assert transport.requests[0].headers["authorization"] == "Bearer key-one"
    assert transport.requests[1].headers["authorization"] == "Bearer key-two"


def test_missing_key_raises_before_any_transport_call(monkeypatch):
    monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)
    transport = ScriptedTransport([])
    client = _client(transport=transport)
    with pytest.raises(LlmConfigError, match="OMNIROUTE_API_KEY"):
        client.complete("prompt")
    assert transport.requests == []


def test_key_never_stored_on_the_client_object():
    def transport(url, data, headers, timeout):
        return TransportResponse(200, openai_chat_body("ok"))

    client = _client(transport=transport)
    client.complete("prompt")
    for name, value in vars(client).items():
        assert FAKE_ROUTER_KEY not in repr(value), f"key leaked into client.{name}"
    assert FAKE_ROUTER_KEY not in repr(client)


def test_http_error_message_never_contains_the_key_and_names_the_router():
    transport = ScriptedTransport([TransportResponse(401, openai_error_body("invalid api key"))])
    client = _client(transport=transport)
    with pytest.raises(LlmHttpError) as excinfo:
        client.complete("prompt")
    assert FAKE_ROUTER_KEY not in str(excinfo.value)
    assert excinfo.value.status == 401
    assert "OmniRoute" in str(excinfo.value)


# --- malformed / refused / truncated responses surface, never repaired ------


def test_empty_choices_returns_empty_string():
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body(None))])
    client = _client(transport=transport)
    assert client.complete("prompt") == ""


def test_truncated_json_is_returned_verbatim_not_repaired():
    truncated = '{"mechanism": "who pays us, and w'
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body(truncated, finish_reason="length"))])
    client = _client(transport=transport)
    assert client.complete("prompt") == truncated


def test_content_parts_list_is_concatenated():
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body(["hel", "lo"]))])
    client = _client(transport=transport)
    assert client.complete("prompt") == "hello"


def test_non_json_200_body_raises_rather_than_guessing():
    transport = ScriptedTransport([TransportResponse(200, b"<html>router dashboard</html>")])
    client = _client(transport=transport)
    with pytest.raises(LlmProtocolError):
        client.complete("prompt")


def test_malformed_response_flows_through_to_the_audits_checklist_fail_closed():
    from audits.checklist import CheckStatus, run_checklist

    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("{not valid json"))])
    client = _client(transport=transport)
    report = run_checklist(client, "tribute-1", {"note": "test"})
    assert report.passed is False
    assert all(result.status == CheckStatus.NOT_RUN for result in report.results)


# --- retries and timeouts ----------------------------------------------------


def test_retries_a_transient_transport_error_then_succeeds():
    transport = ScriptedTransport(
        [LlmTransportError("connection reset"), TransportResponse(200, openai_chat_body("recovered"))]
    )
    sleeps = []
    client = _client(transport=transport, sleeps=sleeps, max_retries=2)
    assert client.complete("prompt") == "recovered"
    assert len(transport.requests) == 2
    assert sleeps == [1.0]


def test_retries_429_and_5xx():
    transport = ScriptedTransport(
        [
            TransportResponse(429, openai_error_body("rate limited")),
            TransportResponse(503, openai_error_body("upstream overloaded")),
            TransportResponse(200, openai_chat_body("finally")),
        ]
    )
    client = _client(transport=transport, max_retries=2)
    assert client.complete("prompt") == "finally"
    assert len(transport.requests) == 3


def test_exhausting_retries_raises_the_last_error():
    calls = []
    inner = always_transport_error("persistent network failure")

    def counting_transport(url, data, headers, timeout):
        calls.append(1)
        return inner(url, data, headers, timeout)

    client = _client(transport=counting_transport, max_retries=2)
    with pytest.raises(LlmTransportError):
        client.complete("prompt")
    assert len(calls) == 3


def test_non_retryable_4xx_raises_immediately_without_retry():
    transport = ScriptedTransport([TransportResponse(400, openai_error_body("bad request"))])
    client = _client(transport=transport, max_retries=3)
    with pytest.raises(LlmHttpError) as excinfo:
        client.complete("prompt")
    assert excinfo.value.status == 400
    assert len(transport.requests) == 1


def test_timeout_is_passed_through_to_the_transport():
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok"))])
    client = _client(transport=transport, timeout_seconds=7.5)
    client.complete("prompt")
    assert transport.requests[0].timeout == 7.5


# --- spend recording: provider, model, and the unknown-cost rule -------------


def test_every_completion_records_provider_omniroute_and_the_model(tmp_path):
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok", prompt_tokens=1000, completion_tokens=500))])
    client = _client(transport=transport, ledger_dir=tmp_path, clock=lambda: date(2026, 9, 14))
    client.complete("prompt")
    text = (tmp_path / "2026-09.md").read_text(encoding="utf-8")
    assert "| 2026-09-14 | llm_api |" in text
    assert "via omniroute" in text
    assert UNPRICED_MODEL in text
    assert "1000 in / 500 out" in text


def test_unpriced_model_is_recorded_as_unknown_never_zero(tmp_path):
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok", prompt_tokens=900_000, completion_tokens=900_000))])
    client = _client(transport=transport, ledger_dir=tmp_path)
    client.complete("prompt")
    text = (tmp_path / "2026-09.md").read_text(encoding="utf-8")
    row = [line for line in text.splitlines() if "llm_api" in line][0]
    assert "| unknown |" in row
    assert "UNPRICED" in row
    assert "0.0000" not in row
    # bursar does not sum it as a number: it reports the row, never a $0.
    rows, errors = parse_ledger_dir(tmp_path)
    assert rows == []
    assert len(errors) == 1 and "amount_usd" in errors[0].reason


def test_priced_model_through_the_router_gets_a_sticker_estimate(tmp_path):
    transport = ScriptedTransport(
        [TransportResponse(200, openai_chat_body("ok", prompt_tokens=1_000_000, completion_tokens=1_000_000))]
    )
    client = _client(transport=transport, ledger_dir=tmp_path, model="claude-haiku-4-5")
    client.complete("prompt")
    rows, errors = parse_ledger_dir(tmp_path)
    assert errors == []
    assert len(rows) == 1
    assert rows[0].amount_usd == Decimal("6.0000")
    assert rows[0].is_estimate is True
    assert "via omniroute" in rows[0].notes


def test_a_response_with_no_usage_block_still_leaves_a_row(tmp_path):
    """A free-tier call whose usage accounting is missing is exactly the
    call whose cost is unknown — it must not vanish from the ledger."""
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("A" * 500, usage=False))])
    client = _client(transport=transport, ledger_dir=tmp_path)
    assert len(client.complete("prompt")) == 500
    text = (tmp_path / "2026-09.md").read_text(encoding="utf-8")
    assert "0 in / 0 out" in text
    assert "| unknown |" in text


def test_malformed_usage_value_does_not_destroy_the_completion(tmp_path):
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("the answer", prompt_tokens="many", completion_tokens=3))])
    client = _client(transport=transport, ledger_dir=tmp_path)
    assert client.complete("prompt") == "the answer"


def test_ledger_write_failure_does_not_break_a_successful_completion(tmp_path):
    unwritable = tmp_path / "not_a_directory"
    unwritable.write_text("a file, not a dir", encoding="utf-8")
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok"))])
    client = _client(transport=transport, ledger_dir=unwritable)
    assert client.complete("prompt") == "ok"


# --- the DATA-HANDLING tripwire ---------------------------------------------


@pytest.mark.parametrize(
    "poison",
    [
        "log excerpt: auth failed for sk-ant-api03-abcdefghijklmnop",
        "headers sent: KALSHI-ACCESS-KEY: 1234, KALSHI-ACCESS-SIGNATURE: ...",
        "pasted env:\nSUPABASE_SERVICE_KEY=eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.abcdefghijklmnopqrstuvwxyz",
        "RECORDER_SLACK_WEBHOOK_URL=https://hooks.slack.com/services/T000/B000/XXXX",
        "-----BEGIN RSA PRIVATE KEY-----\nMIIE...",
        "OMNIROUTE_API_KEY=" + FAKE_ROUTER_KEY,
    ],
)
def test_credential_shaped_prompt_is_refused_before_the_key_is_read_or_the_transport_touched(monkeypatch, tmp_path, poison):
    monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)  # a refusal must come before the key is even needed
    transport = ScriptedTransport([])
    client = _client(transport=transport, ledger_dir=tmp_path)
    with pytest.raises(LlmDataHandlingError) as excinfo:
        client.complete(poison)
    assert transport.requests == []
    assert not list(tmp_path.iterdir()), "a refused prompt must not be billed or recorded"
    # The refusal names the pattern, never the secret it refused.
    assert FAKE_ROUTER_KEY not in str(excinfo.value)
    assert "hooks.slack.com" not in str(excinfo.value)


def test_credential_shaped_system_text_is_refused_too():
    transport = ScriptedTransport([])
    client = _client(transport=transport)
    with pytest.raises(LlmDataHandlingError, match="system"):
        client.complete("summarize the test log", system="context: ANTHROPIC_API_KEY=sk-ant-api03-xyz")
    assert transport.requests == []


@pytest.mark.parametrize(
    "benign",
    [
        "FAILED tests/llmclients/test_factory.py::test_build_client_refuses_when_disabled - LlmDisabledError",
        "ANTHROPIC_API_KEY=\nLLMCLIENTS_LIVE_ENABLED=false",  # the .env.example shape: empty values
        "the operator asked whether the risk task is ready to ship",
        "draft: Round 16 added an OpenAI-compatible client for the cheap tier",
        "2026-09-14 04:00:01 warden: 0 predicates tripped, 3 evaluated",
    ],
)
def test_test_output_log_excerpts_and_draft_prose_pass_the_tripwire(benign):
    transport = ScriptedTransport([TransportResponse(200, openai_chat_body("ok"))])
    client = _client(transport=transport)
    assert client.complete(benign) == "ok"
