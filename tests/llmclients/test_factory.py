"""The OFF-by-default gate: nothing constructs a live client unless
``LLMCLIENTS_LIVE_ENABLED`` is set (docs/parallel-tracks.md Track BD)."""
from __future__ import annotations

import pytest

from llmclients.anthropic_client import AnthropicClient
from llmclients.config import AnthropicClientConfig, ModelTier
from llmclients.errors import LlmDisabledError
from llmclients.factory import build_client, is_live_enabled


def test_default_config_is_disabled():
    assert is_live_enabled(AnthropicClientConfig(_env_file=None)) is False


def test_build_client_refuses_when_disabled():
    with pytest.raises(LlmDisabledError):
        build_client(config=AnthropicClientConfig(_env_file=None))


def test_build_client_refuses_by_default_with_no_config_argument(monkeypatch):
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    with pytest.raises(LlmDisabledError):
        build_client()


def test_build_client_succeeds_once_enabled():
    config = AnthropicClientConfig(_env_file=None, live_enabled=True)
    client = build_client(ModelTier.MID, config=config)
    assert isinstance(client, AnthropicClient)


def test_env_flag_enables_build_client(monkeypatch):
    monkeypatch.setenv("LLMCLIENTS_LIVE_ENABLED", "true")
    client = build_client()
    assert isinstance(client, AnthropicClient)


def test_direct_construction_is_unaffected_by_the_flag():
    """The flag gates build_client, not the class itself — a caller (or a
    test) can always construct AnthropicClient directly with an injected
    fake transport. What is OFF by default is any code path that would
    reach a real transport without an explicit opt-in."""
    client = AnthropicClient(ModelTier.CHEAP, config=AnthropicClientConfig(_env_file=None))
    assert isinstance(client, AnthropicClient)
