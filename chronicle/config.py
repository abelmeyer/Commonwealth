"""Chronicle configuration — credentials from env only.

Never hardcoded, never committed (CLAUDE.md hard safety invariants). Reads
the same ``SUPABASE_URL`` / ``SUPABASE_SERVICE_KEY`` pair every other package
in this repo uses (``mission_control.config.MissionControlConfig``,
``intake.config.IntakeConfig``) — one ``.env`` configures all of them.
"""
from __future__ import annotations

from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ChronicleConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: Optional[str] = Field(default=None, alias="SUPABASE_URL")
    supabase_service_key: Optional[str] = Field(default=None, alias="SUPABASE_SERVICE_KEY")


class CredentialsNotConfigured(RuntimeError):
    """Raised when the Chronicle reader is opened with no Supabase credentials set."""
