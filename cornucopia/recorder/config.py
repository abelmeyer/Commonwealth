"""Recorder configuration (pydantic-settings), loaded from environment / .env.

Secrets (e.g. the Slack webhook URL) come from the environment only, never
hard-coded and never committed — see CLAUDE.md safety invariants. The D1 symbol
universe is loaded from a versioned YAML file so it is reviewable in git.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_UNIVERSE_PATH = REPO_ROOT / "config" / "d1_universe.yaml"


class RecorderConfig(BaseSettings):
    """Runtime configuration for the D1 crypto-perp recorder."""

    model_config = SettingsConfigDict(env_prefix="RECORDER_", env_file=".env", extra="ignore")

    # ArcticDB storage location. LMDB path for a single home node; swap for an
    # S3/mongo URI when the VPS node and central store come online.
    arctic_uri: str = Field(default=f"lmdb://{REPO_ROOT / 'data' / 'arctic'}")

    # Which store this node writes AND reads (D-193). ``tape``: write-once
    # Parquet under ``tape_root`` in the tape/v1 layout, shipped nightly to R2
    # (D-191) — its disk use is the data, not the number of writes, which is
    # what filled the droplet twice under ArcticDB (D-094). ``arctic``: the old
    # store, kept one round as an escape hatch. The Kalshi poller, QC, recorder
    # health, the Capitol and the funnel all read this same switch
    # (cornucopia/tape/select.py), so a node cannot write one store and audit
    # another.
    store_backend: Literal["tape", "arctic"] = Field(default="tape")
    # ``<repo>/data/tape`` is ``/opt/commonwealth/data/tape`` on the droplet.
    tape_root: Path = Field(default=REPO_ROOT / "data" / "tape")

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

    # --- book depth: TWO dials, and the difference between them is D-114 -----
    #
    # book_max_depth is handed to cryptofeed and caps the book *cryptofeed
    # itself* maintains. It is NOT a storage dial and it is dangerous: cryptofeed
    # rounds it up to the venue's nearest offered depth for the subscription, then
    # truncates its own book to the requested number with a C extension that
    # deletes evicted levels silently. Levels the venue still considers live can
    # therefore vanish from cryptofeed's model and never come back, and no
    # recorder downstream can recover them. Set on the VPS to 3 on 2026-08-06 to
    # save disk; D-094 proved the next day that disk was never the problem
    # (retained ArcticDB versions were), so the cap bought nothing and cost the
    # book channel its reconstructability. DEFAULT None = full depth, which is
    # the only setting under which cryptofeed's own book is provably lossless.
    book_max_depth: Optional[int] = Field(default=None, gt=0)

    # book_record_depth is the storage dial: how many levels per side the
    # RECORDER writes. Safe to set, because the recorder diffs (bookdiff.py) and
    # emits an explicit size-0 removal for every level leaving the window — a
    # cap is only lossy when the capper stays silent about its evictions.
    # None records every level received. 10 covers the touch, queue-position and
    # OFI work in SPEC §6 and keeps a taker walk honest at retail size.
    book_record_depth: Optional[int] = Field(default=10, gt=0)

    # Emit a full book snapshot when this many seconds of FEED time have passed
    # since the last one, per instrument. Bounds how far a reader must scan back
    # to reconstruct, and bounds the blast radius of a dropped write batch to one
    # interval. The shipped store has snapshots only on reconnect: the committed
    # fixture contains two snapshot instants in 52 hours. At depth 10 this costs
    # 20 rows per interval per instrument (~29k rows/day at 60 s) against
    # ~500k/day of deltas. None disables it — not recommended.
    book_snapshot_seconds: Optional[float] = Field(default=60.0, gt=0)

    universe_path: Path = Field(default=DEFAULT_UNIVERSE_PATH)

    # Single-instance lock (D-047): a second recorder writing the same store
    # interleaves appends and silently drops data. Keep next to the data root.
    lock_path: Path = Field(default=REPO_ROOT / "data" / "recorder.pid")

    # One-way alerting (D-043: Slack). Optional; recording never depends on it.
    # typing.Optional (not `str | None`) so pydantic can evaluate the field on 3.9.
    slack_webhook_url: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def _depths_are_coherent(self) -> "RecorderConfig":
        """Refuse to record deeper than we receive.

        ``book_record_depth > book_max_depth`` would silently write a book that
        is short of the depth it claims — the recorder would look correct while
        the deep levels simply never arrived. Fail at construction instead.
        """
        if (
            self.book_max_depth is not None
            and self.book_record_depth is not None
            and self.book_record_depth > self.book_max_depth
        ):
            raise ValueError(
                f"book_record_depth={self.book_record_depth} exceeds "
                f"book_max_depth={self.book_max_depth}: the recorder would claim a depth "
                "cryptofeed is not subscribed to. Raise RECORDER_BOOK_MAX_DEPTH (or unset "
                "it for full depth, the recommended setting) or lower "
                "RECORDER_BOOK_RECORD_DEPTH."
            )
        return self

    def load_universe(self) -> dict[str, Any]:
        """Read the versioned D1 universe YAML (venues -> symbols + channels)."""
        with open(self.universe_path) as fh:
            data = yaml.safe_load(fh)
        if not data or "venues" not in data:
            raise ValueError(f"universe file {self.universe_path} missing top-level 'venues'")
        return data
