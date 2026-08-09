"""Recorder-health loop (SPEC §16 loop 1) — wired to
``cornucopia.qc.flows.check_health``.

The recorder (``run_recorder.py``) runs as its own long-lived ``systemd``
process outside Prefect entirely (D-053, D-076/D-077); this module is only
the Prefect-visible half of that loop — liveness/health reporting against the
ArcticDB store the recorder writes to. Health checking already exists as
``cornucopia.qc.flows.check_health`` (D-042); this module delegates to it
rather than reimplementing it, and the schedule is read from
``cornucopia.qc.config.QCConfig.health_interval_seconds`` rather than
duplicated as a literal, so the two can never drift apart.

It intentionally has no method that starts, stops, restarts, or reconfigures
the recorder process itself, and never will (CLAUDE.md hard invariant,
``flows/__init__.py`` point 1; enforced by AST scan in
``tests/flows/test_invariants.py`` and by
``tests/flows/test_skeletons.py::test_recorder_skeleton_exposes_only_run``,
which pins the object down to a single public callable, ``run``).

``config`` and ``checker`` are injectable (default: the real ``QCConfig`` /
``cornucopia.qc.flows.check_health``, imported lazily) so ``tests/flows`` can
prove this wiring — including that a mid-run failure propagates rather than
being swallowed — without needing a real ArcticDB store or Slack webhook.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from .skeleton import WiredLoop


def _default_config() -> Any:
    from cornucopia.qc.config import QCConfig

    return QCConfig()


def _default_checker(config: Any, now: Optional[Any] = None) -> Any:
    from cornucopia.qc import flows as qc_flows

    return qc_flows.check_health(config, now=now)


def check_recorder_health_loop(
    config: Optional[Any] = None,
    now: Optional[Any] = None,
    checker: Optional[Callable[..., Any]] = None,
) -> Any:
    """Run one recorder-health check (ArcticDB staleness only — this never
    touches the recorder process itself). ``checker`` defaults to the real
    ``cornucopia.qc.flows.check_health`` — whatever it returns is returned
    unchanged, and whatever it raises propagates unchanged; this function
    never catches anything on its behalf.
    """
    config = config if config is not None else _default_config()
    checker = checker if checker is not None else _default_checker
    return checker(config, now=now)


RECORDER_LOOP = WiredLoop(
    name="recorder-health",
    spec_ref="SPEC §16 loop 1 (Recorder loop)",
    schedule=f"every {_default_config().health_interval_seconds:.0f}s",
    depends_on=(),  # the base loop; nothing else needs to be up first
    _impl=check_recorder_health_loop,
)


def recorder_flow(*args, **kwargs):
    return RECORDER_LOOP.run(*args, **kwargs)


def _main() -> int:  # pragma: no cover - exercised only as a systemd ExecStart
    """Entry point for ``deploy/commonwealth-recorder-health.service`` (see
    ``deploy/``): one health check, default (real) config and checker. Exit
    0 unless stale/missing feeds were found (mirrors ``run_qc.py --once``'s
    exit-code convention).
    """
    stale = recorder_flow()
    return 0 if not stale else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
