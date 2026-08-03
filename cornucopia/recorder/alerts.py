"""One-way Slack alerting for every loop (D-043, superseding D-024's Discord pick; D-019).

Strictly one-way: this module can POST a notification to a Slack incoming
webhook and nothing else. It never reads from Slack and can take no trading
action — the D-019 invariant. Uses only the standard library (urllib) so
alerting adds no dependency to the recorder. If no webhook is configured it
degrades to a log line; recording never depends on alert delivery succeeding.

Slack incoming webhooks are bound to one channel at creation, so each loop's
config points its own webhook at its own channel (#recorder-gaps, #qc, #risk,
#daily-summary — the D-024 channel scheme, carried over to Slack unchanged).
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

log = logging.getLogger("recorder.alerts")

# Slack attachment bar colors by severity.
_COLORS = {"info": "#95a5a6", "warn": "#f1c40f", "risk": "#e74c3c"}


class SlackAlerter:
    def __init__(self, webhook_url: str | None, timeout: float = 5.0) -> None:
        self.webhook_url = webhook_url
        self.timeout = timeout

    def send(self, title: str, message: str, severity: str = "info") -> bool:
        """POST an attachment to the webhook. Returns True on success, never raises."""
        if not self.webhook_url:
            log.warning("alert (no webhook configured) [%s] %s: %s", severity, title, message)
            return False
        payload = {
            "attachments": [
                {
                    "color": _COLORS.get(severity, _COLORS["info"]),
                    "title": title,
                    "text": message,
                    "fallback": f"[{severity}] {title}: {message}",
                }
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
            log.error("Slack alert failed: %s", exc)
            return False
