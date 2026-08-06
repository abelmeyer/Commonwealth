"""Mission Control configuration — credentials from env only.

Never hardcoded, never committed. ``.env.example`` carries only empty
placeholders for these two names (CLAUDE.md hard safety invariants).
"""
from __future__ import annotations

from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MissionControlConfig(BaseSettings):
    """Reads ``SUPABASE_URL`` / ``SUPABASE_SERVICE_KEY`` exactly as named —

    the same env vars the Supabase Python client itself is conventionally
    pointed at, so one .env pair configures both this package and any other
    tool reading the same project (mirrors ``EdgarConfig``'s
    ``EDGAR_IDENTITY`` trick). No ``env_prefix``: these names are fixed by
    the charter, not namespaced per-package.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: Optional[str] = Field(default=None, alias="SUPABASE_URL")
    supabase_service_key: Optional[str] = Field(default=None, alias="SUPABASE_SERVICE_KEY")


class CredentialsNotConfigured(RuntimeError):
    """Raised when Mission Control is opened with no Supabase credentials set."""
