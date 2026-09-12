"""QC / recorder-health configuration (pydantic-settings), loaded from env / .env.

Offline gap tolerances are per-channel and deliberately different from the
online detector's: the online 30s book/trade tolerance answers "is the feed
alive right now?", while the offline question is "was anything unexplained
missing from what landed on disk?". A book feed silent for a minute is a
recording gap; a *trades* channel silent for ten minutes is usually just a
quiet market — trades sparsity is market behavior, and the book channel's
continuity is the recording-continuity signal the 72h acceptance reads
(D-042). Kalshi channels are snapshot-polled, so their tolerance is a
multiple of the poll cadence.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..recorder import schemas as S

REPO_ROOT = Path(__file__).resolve().parents[2]


class QCConfig(BaseSettings):
    """Runtime configuration for the QC loop and recorder-health checks."""

    model_config = SettingsConfigDict(env_prefix="QC_", env_file=".env", extra="ignore")

    # Same ArcticDB store the recorder and Kalshi poller write to.
    arctic_uri: str = Field(default=f"lmdb://{REPO_ROOT / 'data' / 'arctic'}")

    d1_universe_path: Path = Field(default=REPO_ROOT / "config" / "d1_universe.yaml")
    d3_universe_path: Path = Field(default=REPO_ROOT / "config" / "d3_universe.yaml")

    # Nightly QC audits this much trailing history.
    window_hours: float = Field(default=24.0, gt=0)

    # The audit reads the window in slices of this length rather than pulling it
    # all into memory (D-071). A 24h depth-10 L2 window for three symbols does
    # not fit in a 1 GB droplet: the first real run on the VPS was OOM-killed
    # (exit 137) with nothing audited. Peak memory now scales with the SLICE,
    # not the window, so the audit's footprint is independent of how much
    # history it covers. Lower this on a memory-tight node; it changes only
    # memory use, never the report — an equivalence test pins that.
    chunk_minutes: float = Field(default=30.0, gt=0)

    # Where nightly reports land (data/ is gitignored).
    report_dir: Path = Field(default=REPO_ROOT / "data" / "qc")

    # Offline per-channel gap tolerances, seconds (see module docstring).
    book_gap_seconds: float = Field(default=60.0, gt=0)
    trades_gap_seconds: float = Field(default=900.0, gt=0)
    slow_gap_seconds: float = Field(default=7200.0, gt=0)     # funding / open_interest
    kalshi_gap_seconds: float = Field(default=600.0, gt=0)    # ~5x the 2-min poll cadence
    # Resolutions are events, not a heartbeat — see offline_tolerance below.
    resolution_gap_seconds: float = Field(default=30 * 24 * 3600.0, gt=0)

    # Recorder-health cadence (Prefect interval) and nightly QC schedule (cron,
    # evaluated in the node's local timezone by Prefect).
    health_interval_seconds: float = Field(default=900.0, ge=60.0)
    nightly_cron: str = Field(default="30 3 * * *")

    # One-way alerting to the #qc channel (D-043: Slack). Optional; log-only if unset.
    slack_webhook_url: Optional[str] = Field(default=None)

    def offline_tolerance(self, channel: str) -> float:
        if channel == S.CHANNEL_BOOK:
            return self.book_gap_seconds
        if channel == S.CHANNEL_TRADES:
            return self.trades_gap_seconds
        if channel in (S.CHANNEL_KALSHI_BOOK, S.CHANNEL_KALSHI_TRADES):
            return self.kalshi_gap_seconds
        if channel == S.CHANNEL_KALSHI_RESOLUTIONS:
            # A resolution has no cadence to be late for: a market settles
            # once and that row is the whole feed (D-151). The tolerance here
            # only bounds the edge-gap arithmetic — the honest reading of
            # "silence" on this channel is "the market has not ended yet",
            # which is why the Capitol reports it as `final`, never `silent`.
            return self.resolution_gap_seconds
        return self.slow_gap_seconds

    def tolerances(self) -> dict:
        return {channel: self.offline_tolerance(channel) for channel in S.SCHEMAS}
