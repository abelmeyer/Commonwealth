"""Attack surface 1b — can a live API call happen with the flag off?

The claim under attack, from ``llmclients/__init__.py``: "Production wiring
... goes through :func:`build_client`, which refuses unless
``LLMCLIENTS_LIVE_ENABLED=true`` — off in every test and in CI", and from
``build_client``'s own refusal message: "llmclients ships no client-construction
path that bypasses this".

``build_client`` does refuse (armor below). But ``AnthropicClient`` is exported
from the package's ``__all__``, its constructor checks nothing, and its default
transport is the real one — so ``AnthropicClient().complete(...)`` POSTs to
api.anthropic.com with the key attached and the flag unset. No socket opens in
this file: ``conftest`` blocks ``urlopen`` and each test installs a spy that
records the attempt.
"""
from __future__ import annotations

import urllib.request

import pytest

import llmclients
from llmclients import (
    AnthropicClient,
    AnthropicClientConfig,
    LlmDisabledError,
    build_client,
    is_live_enabled,
)

LIVE_RESPONSE = (
    b'{"content":[{"type":"text","text":"live"}],'
    b'"usage":{"input_tokens":5,"output_tokens":7}}'
)


@pytest.fixture(autouse=True)
def _flag_off_and_key_present(monkeypatch):
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-REDTEAM-II")


class _Response:
    status = 200

    def read(self):
        return LIVE_RESPONSE

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _spy(monkeypatch):
    """Replace urlopen with a recorder; returns the list it appends to."""
    calls = []

    def recording_urlopen(request, timeout=None):
        calls.append(
            {
                "url": request.full_url,
                "method": request.method,
                "headers": dict(request.header_items()),
                "timeout": timeout,
            }
        )
        return _Response()

    monkeypatch.setattr(urllib.request, "urlopen", recording_urlopen)
    return calls


# --------------------------------------------------------------------- armor


def test_the_flag_is_off_by_default():
    assert is_live_enabled(AnthropicClientConfig(_env_file=None)) is False


def test_build_client_refuses_with_the_flag_off():
    with pytest.raises(LlmDisabledError):
        build_client(config=AnthropicClientConfig(_env_file=None))


def test_a_missing_key_raises_before_any_transport_is_touched(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    calls = _spy(monkeypatch)
    from llmclients import LlmConfigError

    with pytest.raises(LlmConfigError):
        AnthropicClient(ledger_dir=tmp_path).complete("hello")
    assert calls == []


def test_importing_the_package_opens_nothing(monkeypatch):
    calls = _spy(monkeypatch)
    import importlib

    importlib.reload(llmclients)
    assert calls == []


# ------------------------------------------------------------------ the hole


def test_a_directly_constructed_client_uses_the_real_transport(tmp_path):
    """Documents reality: no injection, no flag, the live transport."""
    client = AnthropicClient(ledger_dir=tmp_path)
    assert client._transport is llmclients.transport.urllib_transport


@pytest.mark.xfail(
    strict=True,
    reason="R2: AnthropicClient is exported and its constructor/complete() never consult "
    "live_enabled, so the documented gate is advisory — a caller that constructs the "
    "class directly bills the account with LLMCLIENTS_LIVE_ENABLED unset. Fix: check the "
    "flag in complete() (or in __init__ when no transport is injected), not only in "
    "build_client.",
)
def test_a_direct_construction_should_not_reach_the_network_with_the_flag_off(
    tmp_path, monkeypatch
):
    calls = _spy(monkeypatch)
    AnthropicClient(ledger_dir=tmp_path).complete("what is 2+2")
    assert calls == [], (
        f"POSTed to {calls and calls[0]['url']} with the live flag off; "
        f"x-api-key header present: "
        f"{bool(calls and 'x-api-key' in {k.lower() for k in calls[0]['headers']})}"
    )


@pytest.mark.xfail(
    strict=True,
    reason="R2 (the same hole, stated as the docstring's own claim): build_client's refusal "
    "says 'llmclients ships no client-construction path that bypasses this', but the class "
    "it constructs is itself exported in __all__.",
)
def test_the_package_should_export_no_construction_path_that_skips_the_gate():
    assert "AnthropicClient" not in llmclients.__all__
