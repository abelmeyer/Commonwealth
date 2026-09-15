"""Vol-surface refit configuration (pydantic-settings), loaded from environment / .env.

Same posture as ``cornucopia/kalshi/config.py``'s ``KalshiPollerConfig``: no
secrets (Deribit's public endpoints need none), every field overridable from
``.env``, and defaults chosen to keep a full BTC+ETH refit (four requests
total, see ``options_lab/deribit.py``) well inside Deribit's public rate
limits without a human ever having to think about pacing.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "vol_surface"


class VolSurfaceConfig(BaseSettings):
    """Runtime configuration for the daily Deribit vol-surface refit."""

    model_config = SettingsConfigDict(env_prefix="VOLSURF_", env_file=".env", extra="ignore")

    api_base: str = Field(default="https://www.deribit.com")

    # HTTP timeout per request; a slow venue must not wedge the whole refit.
    request_timeout: float = Field(default=10.0, gt=0)

    # Minimum gap between HTTP requests (D-168's rationale, applied here): the
    # refit is only four requests a day, so even a generous floor costs at
    # most ~1.5s of pacing — cheap insurance against ever tripping Deribit's
    # public rate limit.
    min_request_interval: float = Field(default=0.2, ge=0.0, le=5.0)

    # A retry is NOT a success: after the last one the error propagates and
    # the currency's day is recorded FAILED with the reason (honest-empty
    # doctrine) — never silently skipped.
    max_retries: int = Field(default=3, ge=0, le=6)
    retry_backoff_seconds: float = Field(default=1.0, gt=0, le=30.0)

    currencies: "tuple[str, ...]" = Field(default=("BTC", "ETH"))

    # Raw SVI has five parameters; SliceQuotes itself refuses fewer than 5
    # strikes, so this floor can never usefully drop below that.
    min_quotes_per_slice: int = Field(default=5, ge=5)

    out_dir: Path = Field(default=DEFAULT_OUT_DIR)
