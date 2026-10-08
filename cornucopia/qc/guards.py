"""Storage-independent health guards (D-191 §5): disk space and QC-report age.

The two failures that went unseen for 11 days (2026-09-16..27): the
droplet's root filesystem filled (every writer died on ENOSPC), and the
nightly QC unit kept firing while writing no report. Neither was a feed going
stale in the store, so the stale-feed check could not see them — it reads the
store, and the store was the thing that had stopped.

These guards therefore read nothing the recorder writes. ``disk`` asks the
kernel (``shutil.disk_usage``); ``qc_report`` looks at file modification
times under the QC report directory. Neither imports a storage backend, so
they keep working through the ArcticDB → Parquet move (D-191/D-193) and while
the store itself is broken.

Both run inside the 15-minute recorder-health pass
(``cornucopia.qc.flows.check_health``), BEFORE the store is read, and alert
through the de-duplicating ``AlertLedger`` (state change, 6-hourly reminder,
recovery). One-way (CLAUDE.md).
"""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import pandas as pd
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .alert_state import AlertLedger

log = logging.getLogger("qc.guards")

REPO_ROOT = Path(__file__).resolve().parents[2]

KEY_DISK = "disk_free"
KEY_QC_REPORT = "qc_report_age"
KEY_STALE_FEEDS = "recorder_stale_feeds"


class GuardConfig(BaseSettings):
    """Guard thresholds. Same ``QC_`` env prefix and .env as ``QCConfig``."""

    model_config = SettingsConfigDict(env_prefix="QC_", env_file=".env", extra="ignore")

    # The filesystem the droplet's data lives on. Root, because on the droplet
    # data/ is not a separate mount and "the disk" is "/".
    disk_path: Path = Field(default=Path("/"))
    # Alert when free space (as `df` reports "Avail") falls below this share.
    disk_free_min_fraction: float = Field(default=0.20, gt=0.0, lt=1.0)

    # Where the nightly QC writes its reports (same default as QCConfig).
    report_dir: Path = Field(default=REPO_ROOT / "data" / "qc")
    # The QC runs nightly at 03:30; 26 h is one missed night plus 2 h of grace.
    qc_report_max_age_hours: float = Field(default=26.0, gt=0.0)

    # De-duplication state for every health alert.
    alert_state_path: Path = Field(default=REPO_ROOT / "data" / "health" / "alert_state.json")
    alert_reminder_hours: float = Field(default=6.0, gt=0.0)

    def ledger(self) -> AlertLedger:
        return AlertLedger(self.alert_state_path, pd.Timedelta(hours=self.alert_reminder_hours))


@dataclass(frozen=True)
class Finding:
    key: str
    active: bool
    signature: str
    title: str
    message: str
    recovery_message: str


def disk_finding(config: GuardConfig, usage: Callable[[Any], Any] = shutil.disk_usage) -> Finding:
    u = usage(str(config.disk_path))
    free = u.free / u.total if u.total else 0.0
    gib = u.free / 2**30
    detail = f"{config.disk_path}: {free:.1%} free ({gib:.1f} GiB of {u.total / 2**30:.1f} GiB)"
    return Finding(
        key=KEY_DISK,
        active=free < config.disk_free_min_fraction,
        signature="low",  # the condition is binary; its size is in the message
        title="Droplet disk low",
        message=f"{detail}; threshold {config.disk_free_min_fraction:.0%}. "
                "Writers die on a full disk (2026-09-16).",
        recovery_message=detail,
    )


def qc_report_finding(config: GuardConfig, now: pd.Timestamp) -> Finding:
    reports = sorted(Path(config.report_dir).glob("*.md"), key=lambda p: p.stat().st_mtime)
    limit = pd.Timedelta(hours=config.qc_report_max_age_hours)
    if not reports:
        return Finding(KEY_QC_REPORT, True, "none",
                       "Nightly QC report missing",
                       f"no QC report at all under {config.report_dir}",
                       "")
    newest = reports[-1]
    written = pd.Timestamp(newest.stat().st_mtime, unit="s", tz="UTC")
    age = now - written
    return Finding(
        key=KEY_QC_REPORT,
        active=age > limit,
        signature="stale",
        title="Nightly QC report missing",
        message=(f"newest report {newest.name} was written {written:%Y-%m-%d %H:%MZ}, "
                 f"{age.total_seconds() / 3600:.1f} h ago (limit {config.qc_report_max_age_hours:g} h)"),
        recovery_message=f"{newest.name} written {written:%Y-%m-%d %H:%MZ}",
    )


def run_guards(alerter: Any, now: pd.Timestamp, config: Optional[GuardConfig] = None,
               ledger: Optional[AlertLedger] = None,
               usage: Callable[[Any], Any] = shutil.disk_usage) -> "list[Finding]":
    """Evaluate both guards and alert on transitions. Never raises: a guard that
    cannot evaluate is itself reported (an unreadable disk is not a healthy one)."""
    config = config if config is not None else GuardConfig()
    ledger = ledger if ledger is not None else config.ledger()
    findings: "list[Finding]" = []
    for key, probe in ((KEY_DISK, lambda: disk_finding(config, usage)),
                       (KEY_QC_REPORT, lambda: qc_report_finding(config, now))):
        try:
            finding = probe()
        except Exception as exc:  # noqa: BLE001 - a broken guard must not stop the pass
            log.error("guard %s could not evaluate: %s", key, exc)
            finding = Finding(key, True, f"error:{type(exc).__name__}",
                              f"Health guard {key} failed", f"could not evaluate: {exc}", "")
        findings.append(finding)
        if finding.active:
            log.warning("guard %s: %s", key, finding.message)
        ledger.notify(alerter, finding.key, active=finding.active, signature=finding.signature,
                      title=finding.title, message=finding.message, now=now,
                      recovery_message=finding.recovery_message)
    return findings
