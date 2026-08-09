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

    # Local, file-based read-only sources (Track AN, D-045): bursar and
    # village have no Supabase table — they are parsed straight off disk.
    # Both default to the repo-relative locations their own packages
    # document (``ledger/README.md``, ``village/README.md``'s worked
    # example) but stay overridable so a real deploy can point elsewhere.
    ledger_dir: str = Field(default="ledger", alias="MC_LEDGER_DIR")
    village_audit_ledger_path: Optional[str] = Field(
        default=None, alias="MC_VILLAGE_AUDIT_LEDGER_PATH"
    )


class CredentialsNotConfigured(RuntimeError):
    """Raised when Mission Control is opened with no Supabase credentials set."""
