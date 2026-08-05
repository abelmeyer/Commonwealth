"""Recorder configuration (pydantic-settings), loaded from environment / .env.

Secrets (e.g. the Slack webhook URL) come from the environment only, never
hard-coded and never committed — see CLAUDE.md safety invariants. The D1 symbol
universe is loaded from a versioned YAML file so it is reviewable in git.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_UNIVERSE_PATH = REPO_ROOT / "config" / "d1_universe.yaml"


class RecorderConfig(BaseSettings):
    """Runtime configuration for the D1 crypto-perp recorder."""

    model_config = SettingsConfigDict(env_prefix="RECORDER_", env_file=".env", extra="ignore")

    # ArcticDB storage location. LMDB path for a single home node; swap for an
    # S3/mongo URI when the VPS node and central store come online.
    arctic_uri: str = Field(default=f"lmdb://{REPO_ROOT / 'data' / 'arctic'}")

    # Which node is this? Recorded into run metadata so home vs VPS feeds are
    # distinguishable when we reconcile the two for the 72h zero-gap acceptance.
    node_id: str = Field(default="home")

    # Batching: flush a channel buffer when it reaches this many rows OR this
    # many seconds since its last flush, whichever comes first.
    flush_max_rows: int = Field(default=5_000, gt=0)
    flush_max_seconds: float = Field(default=5.0, gt=0)

    # Gap detection: a feed silent longer than this (seconds) is flagged stale.
    # The book channel is continuously chatty, so 30s of silence there is a real
    # liveness failure. TRADES are not: a quiet market legitimately goes minutes
    # without a print, and the first live VPS night proved it — ~40 alerts on
    # ETH/SOL trades silent 30-85s while the book never gapped (D-060). Trades
    # therefore get their own, wider bound; funding/OI are slower still.
    gap_book_trade_seconds: float = Field(default=30.0, gt=0)
    gap_trades_seconds: float = Field(default=300.0, gt=0)
    gap_slow_seconds: float = Field(default=3_600.0, gt=0)

    # Book depth cap. None = full depth (every level the venue publishes), which
    # is the highest-fidelity option and by far the largest on disk — the level
    # deltas of a full book dominate all other channels combined. Setting e.g.
    # 10 keeps the top 10 levels per side and cuts stored volume by roughly an
    # order of magnitude. Microstructure work (queue position, OFI) only needs
    # the top of book, so this is a real fidelity/cost dial, not a downgrade.
    # Changing it changes what is recorded — treat it as a versioned decision.
    book_max_depth: Optional[int] = Field(default=None, gt=0)

    universe_path: Path = Field(default=DEFAULT_UNIVERSE_PATH)

    # Single-instance lock (D-047): a second recorder writing the same store
    # interleaves appends and silently drops data. Keep next to the data root.
    lock_path: Path = Field(default=REPO_ROOT / "data" / "recorder.pid")

    # One-way alerting (D-043: Slack). Optional; recording never depends on it.
    # typing.Optional (not `str | None`) so pydantic can evaluate the field on 3.9.
    slack_webhook_url: Optional[str] = Field(default=None)

    def load_universe(self) -> dict[str, Any]:
        """Read the versioned D1 universe YAML (venues -> symbols + channels)."""
        with open(self.universe_path) as fh:
            data = yaml.safe_load(fh)
        if not data or "venues" not in data:
            raise ValueError(f"universe file {self.universe_path} missing top-level 'venues'")
        return data
