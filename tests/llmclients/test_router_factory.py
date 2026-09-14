"""Routing by tier and the router's own OFF-by-default gate
(docs/decisions-inbox/w1-omniroute.md).

The claims: with the router flag off nothing changes; with it on, the CHEAP
tier — and only the CHEAP tier — is the OmniRoute client; a router that is
enabled but misconfigured is a loud ``LlmConfigError`` naming the missing
variable, never a silent Anthropic fallback.
"""
from __future__ import annotations

import pytest

from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier, OpenAiCompatClientConfig
from llmclients.errors import LlmConfigError, LlmDisabledError
from llmclients.factory import ROUTED_TIERS, build_client, build_router_client, is_router_enabled
from llmclients.openai_compat_client import OpenAiCompatClient

FAKE_ROUTER_KEY = "omniroute-fake-factory-key"


def _anthropic_config(tmp_path, **overrides) -> AnthropicClientConfig:
    overrides.setdefault("ledger_dir", tmp_path)
    return AnthropicClientConfig(_env_file=None, **overrides)


def _router_config(**overrides) -> OpenAiCompatClientConfig:
    overrides.setdefault("base_url", "http://127.0.0.1:20128/v1")
    overrides.setdefault("model", "free-tier/some-open-model")
    return OpenAiCompatClientConfig(_env_file=None, **overrides)


@pytest.fixture
def router_key(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_API_KEY", FAKE_ROUTER_KEY)


# --- OFF by default -----------------------------------------------------------


def test_router_flag_defaults_to_false():
    assert AnthropicClientConfig(_env_file=None).router_enabled is False
    assert is_router_enabled(AnthropicClientConfig(_env_file=None)) is False


def test_env_flag_enables_router(monkeypatch):
    monkeypatch.setenv("LLMCLIENTS_ROUTER_ENABLED", "true")
    assert is_router_enabled(AnthropicClientConfig(_env_file=None)) is True


def test_build_router_client_refuses_when_disabled(tmp_path, router_key):
    with pytest.raises(LlmDisabledError, match="LLMCLIENTS_ROUTER_ENABLED"):
        build_router_client(config=_anthropic_config(tmp_path), router_config=_router_config())


def test_build_router_client_refuses_by_default_with_no_config_argument(monkeypatch):
    monkeypatch.delenv("LLMCLIENTS_ROUTER_ENABLED", raising=False)
    with pytest.raises(LlmDisabledError):
        build_router_client()


def test_router_flag_alone_does_not_bypass_the_live_gate(tmp_path, router_key):
    """LIVE_ENABLED is the master switch for any live call; the router flag
    only decides WHERE the cheap tier goes once live calls are allowed."""
    config = _anthropic_config(tmp_path, live_enabled=False, router_enabled=True)
    with pytest.raises(LlmDisabledError, match="LLMCLIENTS_LIVE_ENABLED"):
        build_client(ModelTier.CHEAP, config=config, router_config=_router_config())


# --- routing by tier ------------------------------------------------------------


def test_with_the_router_off_every_tier_is_anthropic_unchanged(tmp_path):
    config = _anthropic_config(tmp_path, live_enabled=True, router_enabled=False)
    for tier in ModelTier:
        assert isinstance(build_client(tier, config=config), AnthropicClient)


def test_with_the_router_on_only_the_cheap_tier_routes(tmp_path, router_key):
    config = _anthropic_config(tmp_path, live_enabled=True, router_enabled=True)
    cheap = build_client(ModelTier.CHEAP, config=config, router_config=_router_config())
    assert isinstance(cheap, OpenAiCompatClient)
    assert cheap._model == "free-tier/some-open-model"
    for tier in (ModelTier.MID, ModelTier.FRONTIER):
        client = build_client(tier, config=config, router_config=_router_config())
        assert isinstance(client, AnthropicClient), f"{tier} must never leave Anthropic"
        assert client._model == config.model_for(tier)


def test_the_routed_tier_set_is_exactly_the_cheap_tier():
    assert ROUTED_TIERS == frozenset({ModelTier.CHEAP})


def test_routed_client_inherits_the_llmclients_ledger_dir(tmp_path, router_key):
    config = _anthropic_config(tmp_path, live_enabled=True, router_enabled=True)
    cheap = build_client(ModelTier.CHEAP, config=config, router_config=_router_config())
    assert cheap._ledger_dir == tmp_path


def test_env_flags_route_the_cheap_tier_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setenv("LLMCLIENTS_LIVE_ENABLED", "true")
    monkeypatch.setenv("LLMCLIENTS_ROUTER_ENABLED", "true")
    monkeypatch.setenv("LLMCLIENTS_LEDGER_DIR", str(tmp_path))
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "http://127.0.0.1:20128/v1")
    monkeypatch.setenv("OMNIROUTE_MODEL", "router-alias")
    monkeypatch.setenv("OMNIROUTE_API_KEY", FAKE_ROUTER_KEY)
    cheap = build_client(ModelTier.CHEAP)
    assert isinstance(cheap, OpenAiCompatClient)
    assert cheap._model == "router-alias"
    assert isinstance(build_client(ModelTier.MID), AnthropicClient)


# --- misconfiguration is a refusal, never a fallback ---------------------------


@pytest.mark.parametrize(
    "missing, overrides, unset_key",
    [
        ("OMNIROUTE_BASE_URL", {"base_url": ""}, False),
        ("OMNIROUTE_MODEL", {"model": ""}, False),
        ("OMNIROUTE_API_KEY", {}, True),
    ],
)
def test_router_enabled_but_misconfigured_names_the_missing_variable(monkeypatch, tmp_path, missing, overrides, unset_key):
    if unset_key:
        monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)
    else:
        monkeypatch.setenv("OMNIROUTE_API_KEY", FAKE_ROUTER_KEY)
    config = _anthropic_config(tmp_path, live_enabled=True, router_enabled=True)
    with pytest.raises(LlmConfigError) as excinfo:
        build_client(ModelTier.CHEAP, config=config, router_config=_router_config(**overrides))
    assert missing in str(excinfo.value)
    assert FAKE_ROUTER_KEY not in str(excinfo.value)


def test_misconfigured_router_never_falls_back_to_anthropic(monkeypatch, tmp_path):
    """The exact failure the charter forbids: every OMNIROUTE_* variable
    absent, router on — the result must be an error, not an AnthropicClient."""
    monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)
    config = _anthropic_config(tmp_path, live_enabled=True, router_enabled=True)
    with pytest.raises(LlmConfigError) as excinfo:
        build_client(ModelTier.CHEAP, config=config, router_config=_router_config(base_url="", model=""))
    message = str(excinfo.value)
    assert "OMNIROUTE_BASE_URL" in message and "OMNIROUTE_MODEL" in message and "OMNIROUTE_API_KEY" in message


def test_misconfigured_router_does_not_affect_the_other_tiers(monkeypatch, tmp_path):
    monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)
    config = _anthropic_config(tmp_path, live_enabled=True, router_enabled=True)
    assert isinstance(build_client(ModelTier.FRONTIER, config=config, router_config=_router_config(base_url="")), AnthropicClient)
