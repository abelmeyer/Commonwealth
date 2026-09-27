"""Prefect wiring for the QC and recorder-health loops (SPEC §16 loops 1–2).

``prefect`` is imported lazily inside :func:`serve_flows` so everything else in
this package — including ``run_once``, the manual/--once path — works without
it. The flows are thin: assemble reader + expectations from config, call the
pure functions in report.py, alert on findings (one-way Slack, D-043 ``#qc``).
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd
import yaml

from ..recorder.alerts import SlackAlerter
from ..tape.select import build_reader
from .config import QCConfig
from .report import (
    QCReport,
    expected_d1_feeds,
    qc_report,
    recorder_health,
    write_report_pair,
)

log = logging.getLogger("qc")


def _expected(config: QCConfig):
    with open(config.d1_universe_path) as fh:
        universe = yaml.safe_load(fh)
    if not universe or "venues" not in universe:
        raise ValueError(f"universe file {config.d1_universe_path} missing top-level 'venues'")
    return expected_d1_feeds(universe)


def run_once(config: QCConfig, now: Optional[pd.Timestamp] = None) -> QCReport:
    """One full QC pass: audit, write both report renderings, alert the summary.

    Two files land per run, from one audit and one report object: the Markdown
    a human reads and the JSON a machine reads (``write_report_pair``). The
    JSON is not a summary of the Markdown and the Markdown is not a pretty-print
    of the JSON — parsing either out of the other is what this exists to
    prevent.
    """
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    window_start = now - pd.Timedelta(hours=config.window_hours)
    reader = build_reader(config.arctic_uri)  # the tape by default (D-193)
    report = qc_report(
        reader, _expected(config), config.tolerances(), window_start, now,
        chunk=pd.Timedelta(minutes=config.chunk_minutes),
    )

    json_path, md_path = write_report_pair(report, config.report_dir)
    log.info("QC report written to %s (+ machine-readable %s)", md_path, json_path)

    SlackAlerter(config.slack_webhook_url).send(
        title="Nightly QC",
        message=report.summary(),
        severity="info" if report.ok else "warn",
    )
    return report


def check_health(config: QCConfig, now: Optional[pd.Timestamp] = None) -> list:
    """One recorder-health pass: alert if the store has gone stale."""
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    reader = build_reader(config.arctic_uri)
    stale = recorder_health(reader, _expected(config), config.tolerances(), now)
    if stale:
        detail = "; ".join(
            f"{s.venue} {s.channel} {s.symbol} "
            + ("has no data at all" if s.age_seconds is None else f"stale {s.age_seconds:.0f}s")
            for s in stale
        )
        log.warning("recorder health: %s", detail)
        SlackAlerter(config.slack_webhook_url).send(
            title="Recorder health", message=detail, severity="warn"
        )
    else:
        log.info("recorder health: all %d expected feeds fresh", len(_expected(config)))
    return stale


def serve_flows(config: QCConfig) -> None:  # pragma: no cover - requires prefect + scheduler
    """Serve both loops under Prefect (blocks). Needs requirements-services.txt.

    Uses Prefect's local ephemeral API when no PREFECT_API_URL is configured;
    if your Prefect version insists on a server, run ``prefect server start``
    in another terminal (or under the supervisor) first.
    """
    import datetime

    from prefect import flow, serve

    @flow(name="nightly-qc")
    def nightly_qc_flow() -> None:
        run_once(config)

    @flow(name="recorder-health")
    def recorder_health_flow() -> None:
        check_health(config)

    serve(
        nightly_qc_flow.to_deployment(name="nightly", cron=config.nightly_cron),
        recorder_health_flow.to_deployment(
            name="every-15m",
            interval=datetime.timedelta(seconds=config.health_interval_seconds),
        ),
    )
