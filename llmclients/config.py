"""Configuration for the real Anthropic adapter: model tier -> model ID
(SPEC §17 LLM tiering), request timeout/retries, and the live-call feature
flag.

Same posture as ``cornucopia.kalshi.config`` / ``cornucopia.recorder.config``:
pydantic-settings loaded from the environment / ``.env``, ``LLMCLIENTS_``
prefixed. Deliberately does NOT include the API key as a field — see
``llmclients.anthropic_client``'s module docstring for why: the key must
never be stored on an object that outlives one ``complete()`` call, and a
settings instance is exactly such an object (constructed once, held by the
client for its lifetime).
"""
from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEDGER_DIR = REPO_ROOT / "ledger"


class ModelTier(str, Enum):
    """SPEC §17 LLM tiering, as it applies to a live API caller.

    FRONTIER's SPEC-designated model (Fable 5) runs only as the Claude Code
    main thread (SPEC §17: "Max plan / Claude Code main thread") — never
    through this API adapter. ``claude-opus-5`` stands in as the nearest
    API-callable equivalent for any future caller that needs a frontier-tier
    live call; override via config if that changes.
    """

    CHEAP = "cheap"
    MID = "mid"
    FRONTIER = "frontier"


class AnthropicClientConfig(BaseSettings):
    """Runtime configuration for :class:`llmclients.anthropic_client.AnthropicClient`."""

    model_config = SettingsConfigDict(env_prefix="LLMCLIENTS_", env_file=".env", extra="ignore")

    # SPEC §17: cheap tier serves the audits checklist and Mentor mechanism
    # drafts; mid tier serves routine implementation; frontier tier serves
    # the Prosecutor and verdict synthesis (see ModelTier's docstring on the
    # frontier caveat).
    cheap_model: str = Field(default="claude-haiku-4-5")
    mid_model: str = Field(default="claude-sonnet-5")
    frontier_model: str = Field(default="claude-opus-5")

    timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=2, ge=0)
    max_tokens: int = Field(default=4096, gt=0)

    # OFF by default (docs/parallel-tracks.md Track BD: "nothing constructs
    # it unless an env flag is set, CI never does"). llmclients.factory is
    # the only path that checks this — see that module's docstring.
    live_enabled: bool = Field(default=False)

    ledger_dir: Path = Field(default=DEFAULT_LEDGER_DIR)

    def model_for(self, tier: ModelTier) -> str:
        """The configured model ID for ``tier``."""
        return {
            ModelTier.CHEAP: self.cheap_model,
            ModelTier.MID: self.mid_model,
            ModelTier.FRONTIER: self.frontier_model,
        }[tier]
