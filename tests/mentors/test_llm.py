"""mentors.llm — the injected LLM seam, response parsing, and the fakes."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mentors.errors import LlmRefusal, MalformedLlmResponse  # noqa: E402
from mentors.llm import (  # noqa: E402
    FakeLlmClient,
    RaisingLlmClient,
    extract_json,
    mechanism_prompt,
    parse_mechanism_response,
)

from tests.mentors.fixtures import VALID_MECHANISM, VALID_MECHANISM_RESPONSE, hypothesis  # noqa: E402


# --- parse_mechanism_response -------------------------------------------------


def test_well_formed_response_yields_the_mechanism_paragraph():
    assert parse_mechanism_response(VALID_MECHANISM_RESPONSE) == VALID_MECHANISM


def test_malformed_response_not_json_fails_loudly():
    with pytest.raises(MalformedLlmResponse):
        parse_mechanism_response("sure, here's a great strategy: buy low sell high")


def test_malformed_response_json_but_wrong_shape_fails_loudly():
    with pytest.raises(MalformedLlmResponse):
        parse_mechanism_response('{"strategy": "buy low sell high"}')


def test_malformed_response_empty_mechanism_fails_loudly():
    with pytest.raises(MalformedLlmResponse):
        parse_mechanism_response('{"mechanism": "   "}')


def test_refusal_is_raised_as_llm_refusal_not_malformed():
    with pytest.raises(LlmRefusal) as excinfo:
        parse_mechanism_response('{"refusal": "insufficient basis to argue a mechanism"}')
    assert "insufficient basis" in str(excinfo.value)


def test_refusal_takes_precedence_over_a_stray_mechanism_key():
    """If a response somehow carries both, refusing is the safer failure
    mode — never silently prefer the mechanism."""
    with pytest.raises(LlmRefusal):
        parse_mechanism_response('{"refusal": "no", "mechanism": "should be ignored"}')


def test_fenced_json_response_is_still_parsed():
    fenced = f"```json\n{VALID_MECHANISM_RESPONSE}\n```"
    assert parse_mechanism_response(fenced) == VALID_MECHANISM


def test_extract_json_returns_none_for_non_dict_json():
    assert extract_json("[1, 2, 3]") is None


def test_extract_json_returns_none_for_garbage():
    assert extract_json("not json{{{") is None


# --- FakeLlmClient -------------------------------------------------------------


def test_fake_llm_client_replays_responses_in_order():
    client = FakeLlmClient([VALID_MECHANISM_RESPONSE, '{"refusal": "second call"}'])
    assert client.complete("prompt one") == VALID_MECHANISM_RESPONSE
    assert client.complete("prompt two") == '{"refusal": "second call"}'


def test_fake_llm_client_records_prompts_sent():
    client = FakeLlmClient([VALID_MECHANISM_RESPONSE])
    client.complete("the actual prompt", system="the system prompt")
    assert client.prompts == [("the system prompt", "the actual prompt")]


def test_fake_llm_client_defaults_to_a_refusal_when_exhausted():
    """An under-scripted fake must not accidentally succeed."""
    client = FakeLlmClient([])
    with pytest.raises(LlmRefusal):
        parse_mechanism_response(client.complete("anything"))


def test_raising_llm_client_surfaces_the_configured_exception():
    boom = RuntimeError("model host unreachable")
    client = RaisingLlmClient(boom)
    with pytest.raises(RuntimeError, match="model host unreachable"):
        client.complete("prompt")


# --- mechanism_prompt: no leakage of anything outside the hypothesis ----------


def test_mechanism_prompt_carries_only_the_hypothesis_fields():
    h = hypothesis()
    prompt = mechanism_prompt(h)
    assert h.name in prompt
    assert h.signal_family in prompt
    assert h.universe in prompt
    for forbidden in ("holdout", "trials_at_entry", "mlflow", "supabase"):
        assert forbidden not in prompt.lower()
