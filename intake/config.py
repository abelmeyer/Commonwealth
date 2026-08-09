"""Intake configuration — credentials from env only.

Same ``SUPABASE_URL`` / ``SUPABASE_SERVICE_KEY`` names ``mission_control``
reads (and the Supabase client's own convention) — one ``.env`` pair
configures every tool that touches the system-of-record. Never hardcoded,
never committed (CLAUDE.md hard safety invariants).
"""
from __future__ import annotations

from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class IntakeConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: Optional[str] = Field(default=None, alias="SUPABASE_URL")
    supabase_service_key: Optional[str] = Field(default=None, alias="SUPABASE_SERVICE_KEY")


class CredentialsNotConfigured(RuntimeError):
    """Raised when intake tries to build a live Supabase client with no env credentials set."""
