"""QC loop (SPEC §16 loop 2) — wired to ``cornucopia.qc.flows.run_once``.

The nightly QC audit's pure logic and Prefect wiring already exist and work
(``cornucopia.qc.flows.run_once`` / ``serve_flows``, D-042). This module never
reimplements that logic; it registers the loop's schedule/dependency metadata
here alongside the other four standing loops (so ``deploy.py`` has one place
to see all five) and delegates ``.run()`` straight through to the real audit.
The schedule itself is read from ``cornucopia.qc.config.QCConfig.nightly_cron``
rather than duplicated as a literal, so the two can never drift apart.

``config`` and ``runner`` are injectable (default: the real ``QCConfig`` /
``cornucopia.qc.flows.run_once``, imported lazily — matching that module's own
lazy ``import prefect`` pattern) so ``tests/flows`` can prove this wiring,
including that a mid-run failure propagates rather than being swallowed,
without needing a real ArcticDB store or Slack webhook.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from .skeleton import WiredLoop


def _default_config() -> Any:
    from cornucopia.qc.config import QCConfig

    return QCConfig()


def _default_runner(config: Any, now: Optional[Any] = None) -> Any:
    from cornucopia.qc import flows as qc_flows

    return qc_flows.run_once(config, now=now)


def run_qc_loop(
    config: Optional[Any] = None,
    now: Optional[Any] = None,
    runner: Optional[Callable[..., Any]] = None,
) -> Any:
    """Run one nightly QC pass. ``runner`` defaults to the real
    ``cornucopia.qc.flows.run_once`` — whatever it returns is returned
    unchanged, and whatever it raises propagates unchanged; this function
    never catches anything on its behalf.
    """
    config = config if config is not None else _default_config()
    runner = runner if runner is not None else _default_runner
    return runner(config, now=now)


QC_LOOP = WiredLoop(
    name="nightly-qc",
    spec_ref="SPEC §16 loop 2 (QC loop)",
    schedule=_default_config().nightly_cron,
    depends_on=("recorder-health",),  # audits what the recorder wrote
    _impl=run_qc_loop,
)


def qc_flow(*args, **kwargs):
    return QC_LOOP.run(*args, **kwargs)


def _main() -> int:  # pragma: no cover - exercised only as a systemd ExecStart
    """Entry point for ``deploy/commonwealth-qc.service`` (see ``deploy/``):
    one QC pass, default (real) config and runner, exit code mirrors the
    report's ``ok`` flag so the systemd unit's own status reflects it.
    """
    report = qc_flow()
    print(report.summary())
    return 0 if report.ok else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
