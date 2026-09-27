"""De-duplicated health alerts: a state change, a 6-hourly reminder, a recovery.

Before this, the recorder-health pass posted the same stale-feed alert to
Slack every 15 minutes for as long as the condition held — 96 identical
messages a day, which is how a channel gets muted and how the two failures of
2026-09-16..27 (a full disk, no nightly QC report) went unseen for 11 days.

Each named condition moves through a small state machine:

    inactive --(becomes active)-----------------> ALERT     (warn)
    active   --(what is wrong changed)----------> ALERT     (warn)
    active   --(unchanged, >= reminder since)---> REMINDER  (warn)
    active   --(becomes inactive)---------------> RECOVERY  (info)
    anything else ------------------------------> nothing

"What is wrong" is a signature string the caller chooses so that it changes
only when the substance does (the SET of stale feeds, not their ages, which
grow every pass).

State lives in one small JSON file under ``data/`` and is committed only
after the message was actually delivered: an alert that failed to post (no
webhook, network down) is re-evaluated — and re-sent — on the next pass rather
than silently recorded as sent. A state file that cannot be read is treated as
empty (the alert fires again: loud beats lost), and one that cannot be written
(a full disk is one of the conditions watched) never raises — the pass keeps
running and the next one re-alerts.

One-way (CLAUDE.md, D-019): this posts through ``SlackAlerter`` and reads
nothing back from Slack.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

import pandas as pd

log = logging.getLogger("qc.alerts")

ALERT = "alert"
REMINDER = "reminder"
RECOVERY = "recovery"

DEFAULT_REMINDER = pd.Timedelta(hours=6)


def decide(prev: Optional[dict], active: bool, signature: str, now: pd.Timestamp,
           reminder: pd.Timedelta = DEFAULT_REMINDER) -> Optional[str]:
    """Pure transition function: what, if anything, to post for one condition."""
    was_active = bool(prev and prev.get("active"))
    if not active:
        return RECOVERY if was_active else None
    if not was_active or prev.get("signature") != signature:
        return ALERT
    last = prev.get("last_sent")
    if last is None or now - pd.Timestamp(last) >= reminder:
        return REMINDER
    return None


class AlertLedger:
    """The persisted state of every de-duplicated condition."""

    def __init__(self, path: Path, reminder: pd.Timedelta = DEFAULT_REMINDER) -> None:
        self.path = Path(path)
        self.reminder = reminder
        self.state: "dict[str, dict[str, Any]]" = self._load()

    def _load(self) -> "dict[str, dict[str, Any]]":
        try:
            data = json.loads(self.path.read_text())
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            log.warning("alert state %s unreadable (%s); treating as empty", self.path, exc)
            return {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(self.state, indent=1, sort_keys=True))
            os.replace(tmp, self.path)
        except OSError as exc:
            log.error("alert state %s not saved (%s); the next pass will re-alert", self.path, exc)

    def notify(self, alerter: Any, key: str, *, active: bool, signature: str, title: str,
               message: str, now: pd.Timestamp, recovery_message: str = "") -> Optional[str]:
        """Post whatever the transition calls for; return the kind posted (or None)."""
        prev = self.state.get(key)
        kind = decide(prev, active, signature, now, self.reminder)
        if kind is None:
            return None
        if kind == RECOVERY:
            since = (prev or {}).get("since")
            text = recovery_message or "condition cleared"
            if since:
                text += f" (had held since {since})"
            delivered = alerter.send(f"RECOVERED: {title}", text, severity="info")
        else:
            prefix = "STILL: " if kind == REMINDER else ""
            text = message
            if kind == REMINDER and prev and prev.get("since"):
                text += f" (since {prev['since']}; next reminder in {self.reminder})"
            delivered = alerter.send(f"{prefix}{title}", text, severity="warn")
        if not delivered:
            log.warning("alert %s/%s not delivered; state unchanged so the next pass retries", key, kind)
            return kind
        if kind == RECOVERY:
            self.state[key] = {"active": False, "signature": "", "since": None, "last_sent": now.isoformat()}
        else:
            since = prev.get("since") if (kind == REMINDER and prev) else now.isoformat()
            self.state[key] = {"active": True, "signature": signature, "since": since,
                               "last_sent": now.isoformat()}
        self._save()
        return kind
