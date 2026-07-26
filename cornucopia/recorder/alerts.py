"""One-way Discord alerting for the recorder (D-024, D-019).

Strictly one-way: this module can POST a notification to a Discord webhook and
nothing else. It never reads from Discord and can take no trading action — the
D-019 invariant. Uses only the standard library (urllib) so alerting adds no
dependency to the recorder. If no webhook is configured it degrades to a log
line; recording never depends on alert delivery succeeding.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

log = logging.getLogger("recorder.alerts")

# Discord embed colors by severity.
_COLORS = {"info": 0x95A5A6, "warn": 0xF1C40F, "risk": 0xE74C3C}


class DiscordAlerter:
    def __init__(self, webhook_url: str | None, timeout: float = 5.0) -> None:
        self.webhook_url = webhook_url
        self.timeout = timeout

    def send(self, title: str, message: str, severity: str = "info") -> bool:
        """POST an embed to the webhook. Returns True on success, never raises."""
        if not self.webhook_url:
            log.warning("alert (no webhook configured) [%s] %s: %s", severity, title, message)
            return False
        payload = {
            "embeds": [
                {"title": title, "description": message, "color": _COLORS.get(severity, _COLORS["info"])}
            ]
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.webhook_url, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return 200 <= resp.status < 300
        except (urllib.error.URLError, TimeoutError) as exc:  # pragma: no cover - network
            log.error("Discord alert failed: %s", exc)
            return False
