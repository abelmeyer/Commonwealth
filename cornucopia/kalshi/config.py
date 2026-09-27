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

    # Minimum gap between HTTP requests, in seconds (D-168). Until the
    # 15-minute crypto series landed, a cycle was a few dozen markets and the
    # poller could fire every request back-to-back without the venue minding.
    # At 249 markets it is ~500 requests (an orderbook and a trades page each)
    # released as fast as urllib can open sockets, and Kalshi answered 429.
    # 0.05s paces that at 20 req/s, which spends ~25s of a 120s cycle and
    # leaves the cadence intact. Raise it if 429s persist; the poller reports
    # them per series rather than hiding them.
    min_request_interval: float = Field(default=0.05, ge=0.0, le=5.0)

    # How many times a request that came back 429 (or 5xx) is retried, with
    # exponential backoff from `retry_backoff_seconds`. A retry is NOT a
    # success: after the last one the error propagates to the per-series
    # handler, which records a failure — a rate-limited poll must never be
    # indistinguishable from a poll that found nothing.
    max_retries: int = Field(default=3, ge=0, le=6)
    retry_backoff_seconds: float = Field(default=1.0, gt=0, le=30.0)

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

    # D-187: how far past one poll cadence the T-minus-lead book window
    # reaches. A market's visit time drifts from cycle to cycle with request
    # latency; the window (poll_seconds + this) must still contain the last
    # visit at or before the decision time or the market loses its only book.
    # Must be below poll_seconds, which keeps it to two snapshots at most.
    lead_book_slack_seconds: float = Field(default=30.0, ge=0.0, le=120.0)

    slack_webhook_url: Optional[str] = Field(default=None)

    def load_universe(self) -> dict[str, Any]:
        """Read the versioned D3 universe YAML (series tickers to track)."""
        with open(self.universe_path) as fh:
            data = yaml.safe_load(fh)
        if not data or "series" not in data or not data["series"]:
            raise ValueError(f"universe file {self.universe_path} missing non-empty 'series'")
        lead = data.get("book_at_lead")
        if lead is not None:
            if not isinstance(lead, dict) or not lead.get("series"):
                raise ValueError(f"{self.universe_path}: 'book_at_lead' needs a non-empty 'series'")
            unknown = set(lead["series"]) - set(data["series"])
            if unknown:
                raise ValueError(f"{self.universe_path}: book_at_lead series not tracked: {sorted(unknown)}")
            minutes = lead.get("lead_minutes")
            if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes <= 0:
                raise ValueError(f"{self.universe_path}: book_at_lead.lead_minutes must be > 0")
        return data
