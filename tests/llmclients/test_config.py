"""Model-tier resolution and the live-call flag default."""
from __future__ import annotations

from llmclients.config import AnthropicClientConfig, ModelTier


def test_default_tier_models_match_spec_17():
    config = AnthropicClientConfig(_env_file=None)
    assert config.model_for(ModelTier.CHEAP) == "claude-haiku-4-5"
    assert config.model_for(ModelTier.MID) == "claude-sonnet-5"
    assert config.model_for(ModelTier.FRONTIER) == "claude-opus-5"


def test_live_enabled_defaults_to_false():
    assert AnthropicClientConfig(_env_file=None).live_enabled is False


def test_env_overrides_tier_model(monkeypatch):
    monkeypatch.setenv("LLMCLIENTS_CHEAP_MODEL", "claude-opus-5")
    config = AnthropicClientConfig(_env_file=None)
    assert config.model_for(ModelTier.CHEAP) == "claude-opus-5"


def test_env_enables_live_flag(monkeypatch):
    monkeypatch.setenv("LLMCLIENTS_LIVE_ENABLED", "true")
    assert AnthropicClientConfig(_env_file=None).live_enabled is True


def test_timeout_and_retries_have_sane_defaults():
    config = AnthropicClientConfig(_env_file=None)
    assert config.timeout_seconds > 0
    assert config.max_retries >= 1
    assert config.max_tokens > 0
