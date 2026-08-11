"""Exporter configuration — credentials from the environment, never committed.

Copied in shape from ``mission_control/config.py`` (that package is deleted the
moment this track merges, D-119, so it is copied rather than imported) with the
same two env names, ``SUPABASE_URL`` / ``SUPABASE_SERVICE_KEY``, so one ``.env``
pair keeps configuring the same project.

The Capitol's normal state today is *neither* variable set. That is not an
error path here — it is THE path (no tribute is registered, no verdict exists),
so :func:`credentials_present` is a question the exporter asks and answers in a
snapshot's ``status``, never an exception it raises at the operator.
"""
from __future__ import annotations

from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CapitolConfig(BaseSettings):
    """Supabase read credentials, if the operator has any configured."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: "Optional[str]" = Field(default=None, alias="SUPABASE_URL")
    supabase_service_key: "Optional[str]" = Field(default=None, alias="SUPABASE_SERVICE_KEY")

    def credentials_present(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_key)


class CredentialsNotConfigured(RuntimeError):
    """Raised when a Supabase read is attempted with no credentials set."""
