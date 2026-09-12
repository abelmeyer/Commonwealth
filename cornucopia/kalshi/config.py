"""Kalshi poller configuration (pydantic-settings), loaded from environment / .env.

Same posture as the D1 recorder config: no secrets in code, the tracked-series
universe lives in a versioned YAML so it is reviewable in git. Public market
data only — the poller never authenticates and can take no trading action.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_UNIVERSE_PATH = REPO_ROOT / "config" / "d3_universe.yaml"


class KalshiPollerConfig(BaseSettings):
    """Runtime configuration for the D3 Kalshi poller."""

    model_config = SettingsConfigDict(env_prefix="KALSHI_", env_file=".env", extra="ignore")

    # Kalshi's public trade API. The elections host serves the whole v2 API.
    api_base: str = Field(default="https://api.elections.kalshi.com/trade-api/v2")

    # SPEC §5 sets the cadence band at 1-5 min; default to the middle of it.
    poll_seconds: float = Field(default=120.0, ge=60.0, le=300.0)

    # HTTP timeout per request; a slow venue must not wedge a whole cycle.
    request_timeout: float = Field(default=10.0, gt=0)

    # Same ArcticDB store as the D1 recorder (kalshi_* channels get their own
    # libraries), so one node has one data root to back up.
    arctic_uri: str = Field(default=f"lmdb://{REPO_ROOT / 'data' / 'arctic'}")

    node_id: str = Field(default="home")

    # Consecutive fully-failed cycles before a warn alert fires.
    alert_after_failed_cycles: int = Field(default=3, ge=1)

    # How far back the FIRST cycle after a restart looks for markets that have
    # settled (D-151). A resolution is recorded once and never changes, so the
    # only risk is missing one that settled while the poller was down — and
    # this poller has been down for weeks at a time. Seven days is the
    # backfill; subsequent cycles only ask for what closed since the last one.
    resolution_lookback_seconds: float = Field(default=7 * 24 * 3600.0, ge=0)

    universe_path: Path = Field(default=DEFAULT_UNIVERSE_PATH)

    slack_webhook_url: Optional[str] = Field(default=None)

    def load_universe(self) -> dict[str, Any]:
        """Read the versioned D3 universe YAML (series tickers to track)."""
        with open(self.universe_path) as fh:
            data = yaml.safe_load(fh)
        if not data or "series" not in data or not data["series"]:
            raise ValueError(f"universe file {self.universe_path} missing non-empty 'series'")
        return data
