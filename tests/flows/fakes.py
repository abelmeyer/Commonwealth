"""Fakes for Prefect, the Cryochamber registry, and the clock (no lifecycle,
no prefect — see flows/__init__.py and flows/contracts.py for why).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import pandas as pd

FIXED_NOW = pd.Timestamp("2026-08-07T04:00:00Z")


def fixed_clock(ts=FIXED_NOW):
    return lambda: ts


# -- registry / tribute ------------------------------------------------------

@dataclass
class FakeTribute:
    id: str
    revival_predicates: list
    status: str = "cryo"


class FakeRegistry:
    """Stands in for lifecycle's Cryochamber registry. Tracks status so tests
    can assert a crashed revive() left the tribute exactly as it was.
    """

    def __init__(self, tributes=None):
        self._by_id = {t.id: t for t in (tributes or [])}

    def add(self, tribute: FakeTribute) -> None:
        self._by_id[tribute.id] = tribute

    def list_cryo_tributes(self):
        return [t for t in self._by_id.values() if t.status == "cryo"]

    def status_of(self, tribute_id: str) -> str:
        return self._by_id[tribute_id].status


# -- predicate checker --------------------------------------------------------

class FakePredicateChecker:
    """Predicate "holds" state is set explicitly per (tribute_id, metric) so
    tests can express exactly which predicates are satisfied.
    """

    def __init__(self, held: "dict[tuple[str, str], bool]"):
        self._held = held

    def holds(self, tribute_id: str, predicate: dict) -> bool:
        key = (tribute_id, predicate["metric"])
        if key not in self._held:
            raise AssertionError(f"FakePredicateChecker: no fixture for {key}")
        return self._held[key]


class RaisingPredicateChecker:
    """Simulates Cornucopia/Observatory being unreachable for one tribute."""

    def __init__(self, raises_for: "set[str]"):
        self._raises_for = raises_for

    def holds(self, tribute_id: str, predicate: dict) -> bool:
        if tribute_id in self._raises_for:
            raise RuntimeError(f"observatory unreachable for {tribute_id}")
        return True


# -- reviver -------------------------------------------------------------------

class FakeReviver:
    """Mutates the same FakeRegistry a tribute lives in, atomically — the one
    call either flips status to "in_arena" or raises and touches nothing.
    """

    def __init__(self, registry: FakeRegistry, crash_for: "set[str]" = frozenset()):
        self.registry = registry
        self.crash_for = crash_for
        self.revived: "list[str]" = []

    def revive(self, tribute_id: str) -> None:
        if tribute_id in self.crash_for:
            # Simulate a crash mid-transition: raise BEFORE any mutation, so
            # the tribute is provably left exactly as it was.
            raise RuntimeError(f"simulated crash reviving {tribute_id}")
        self.registry._by_id[tribute_id].status = "in_arena"
        self.revived.append(tribute_id)


# -- alerter (one-way; no read/poll method exists, on purpose) ----------------

class FakeAlerter:
    def __init__(self):
        self.sent: "list[dict]" = []

    def send(self, title: str, message: str, severity: str = "info") -> bool:
        self.sent.append({"title": title, "message": message, "severity": severity})
        return True


# -- fake Prefect shim ---------------------------------------------------------

@dataclass
class FakeDeployment:
    flow_name: str
    deployment_name: str
    cron: "str | None" = None
    interval: "object | None" = None


class _FakeFlowHandle:
    def __init__(self, name: str, fn):
        self.name = name
        self.fn = fn

    def __call__(self, *args, **kwargs):
        return self.fn(*args, **kwargs)

    def to_deployment(self, name: str, cron=None, interval=None):
        return FakeDeployment(flow_name=self.name, deployment_name=name, cron=cron, interval=interval)


# -- Mentor loop fakes (the two genuinely-unbuilt pieces; mentors/ itself is
#    real and tested, so tests use the real RateLimiter/FakeLlmClient/
#    Hypothesis from mentors/ rather than re-faking an already-built package)
# ------------------------------------------------------------------------

class FakeCandidateSource:
    """Hands back up to ``limit`` queued candidates, in order."""

    def __init__(self, candidates):
        self._candidates = list(candidates)
        self.requested_limits: "list[int]" = []

    def next_batch(self, limit: int):
        self.requested_limits.append(limit)
        return list(self._candidates[:limit])


class FakeIdMinter:
    """Mints predictable, incrementing ids: T-0001, T-0002, ..."""

    def __init__(self, prefix: str = "T-"):
        self._prefix = prefix
        self._n = 0
        self.minted: "list[str]" = []

    def mint(self) -> str:
        self._n += 1
        tribute_id = f"{self._prefix}{self._n:04d}"
        self.minted.append(tribute_id)
        return tribute_id


class FakeTrialCounter:
    def __init__(self, count: int = 0):
        self.count = count

    def current(self) -> int:
        return self.count


# -- Allocator/Report loop fakes ---------------------------------------------

class FakeLiveRecordSource:
    def __init__(self, records=()):
        self._records = list(records)

    def live_track_records(self):
        return list(self._records)


class FakeReconciliationSource:
    def __init__(self, reports=None):
        self._reports = dict(reports or {})

    def latest_reports(self):
        return dict(self._reports)


# -- Bench loop fakes ---------------------------------------------------------
#
# bench/ itself is real and tested, so these fake only the two pieces the
# Bench loop genuinely does not have: the roster of currently-benched
# tributes, and where the shadow journal lives. Shadow days and policies below
# are REAL bench objects, built here rather than imported from
# tests/bench/conftest.py so this suite owns its own fixtures.


class FakeBenchRoster:
    def __init__(self, tributes=()):
        self._tributes = list(tributes)

    def benched_tributes(self):
        return list(self._tributes)


class RaisingBenchRoster:
    """The lifecycle status store being unreachable — nothing to isolate."""

    def benched_tributes(self):
        raise RuntimeError("lifecycle status store unreachable")


class FakeShadowRecordSource:
    """Stands in for ``bench.ShadowJournal`` (same ``days(tribute_id)`` shape).

    ``raises_for`` maps a tribute id to an exception instance, so a test can
    make exactly one tribute's record unreadable and assert the others still
    got their turn.
    """

    def __init__(self, days_by_tribute=None, raises_for=None):
        self._days = {k: tuple(v) for k, v in dict(days_by_tribute or {}).items()}
        self._raises = dict(raises_for or {})
        self.asked_for: "list[str]" = []

    def days(self, tribute_id: str):
        self.asked_for.append(tribute_id)
        if tribute_id in self._raises:
            raise self._raises[tribute_id]
        return self._days.get(tribute_id, ())


def make_shadow_day(date: str, *, tribute_id="T-0002-bench", pod_id="pod-a", realized_pnl=0.0,
                    fees=0.0, orders_offered=1, orders_filled=1, gate_denials=0,
                    orders_unpriceable=0, unrealized_open=0.0, unrealized_close=0.0):
    """One valid ``bench.records.ShadowDay``. Order counts are kept consistent
    by construction so a test that does not care about order accounting cannot
    trip the record's own checks."""
    from bench.records import MARKS_FROM_EVENT_STREAM, ShadowDay

    submitted = orders_filled
    offered = max(orders_offered, submitted + orders_unpriceable + gate_denials)
    return ShadowDay(
        tribute_id=tribute_id,
        pod_id=pod_id,
        date=date,
        venue="paper",
        first_known_ts=f"{date}T09:00:00+00:00",
        last_known_ts=f"{date}T21:00:00+00:00",
        events_observed=4,
        orders_offered=offered,
        orders_unpriceable=orders_unpriceable,
        orders_submitted=submitted,
        orders_filled=orders_filled,
        orders_unfilled=0,
        orders_rejected=0,
        gate_denials=gate_denials,
        reject_codes=(),
        gate_codes=(),
        filled_quantity=1.0,
        filled_notional=50_000.0,
        realized_pnl=realized_pnl,
        fees=fees,
        fees_modelled=True,
        unrealized_open=unrealized_open,
        unrealized_close=unrealized_close,
        positions=(),
        marks=(),
        marks_source=MARKS_FROM_EVENT_STREAM,
        unmarked_instruments=(),
    )


def consecutive_days(count: int, *, per_day: float, first="2026-08-03", **kwargs):
    """``count`` consecutive daily records each realizing ``per_day``."""
    import datetime as _dt

    start = _dt.date.fromisoformat(first)
    return [
        make_shadow_day((start + _dt.timedelta(days=i)).isoformat(), realized_pnl=per_day, **kwargs)
        for i in range(count)
    ]


def an_exit_policy(**overrides):
    """A fully-stated ``bench.ExitPolicy``. A function, not a constant: D-098
    forbids a default policy, and a module-level fixture instance is how a
    package quietly acquires one."""
    from bench.exit import ExitPolicy

    fields = dict(
        min_shadow_days=5,
        net_pnl_ceiling=-100.0,
        repromotion_net_pnl_floor=100.0,
        max_blocked_rate=0.5,
        max_missing_days=0,
        require_complete_marks=False,
        set_by="test-operator",
        set_on="2026-08-10",
        note="fixture policy, stated in full",
    )
    fields.update(overrides)
    return ExitPolicy(**fields)


# -- artifact sink ------------------------------------------------------------


class FakeArtifactSink:
    """Records what a loop asked to persist, without touching a filesystem.

    ``raises`` makes every write fail, which is how the tests prove a store
    failure is alerted and surfaced rather than swallowed.
    """

    def __init__(self, raises=None):
        self.written: "list[dict]" = []
        self._raises = raises

    def record(self, name, data, *, ran_at, status, source, note=None):
        if self._raises is not None:
            raise self._raises
        entry = {
            "name": name,
            "data": data,
            "ran_at": ran_at,
            "status": status,
            "source": source,
            "note": note,
            "path": f"data/flows/{name}/fake.json",
        }
        self.written.append(entry)
        return SimpleNamespace(name=name, path=entry["path"], envelope={"data": data})

    def only(self) -> dict:
        assert len(self.written) == 1, f"expected exactly one artifact, got {len(self.written)}"
        return self.written[0]


class FakePrefect(SimpleNamespace):
    """Minimal stand-in for the ``prefect`` module: just enough of ``flow``
    and ``.to_deployment(...)`` for flows.deploy.build_deployments to be
    exercised without the real dependency installed.
    """

    def __init__(self):
        super().__init__()
        self.served = None
        #: Every decorated flow by name, so a test can invoke a deployment's
        #: actual body and prove it reaches the real loop.
        self.flows: "dict[str, _FakeFlowHandle]" = {}

    def flow(self, name=None, **_kwargs):
        def decorator(fn):
            handle = _FakeFlowHandle(name or fn.__name__, fn)
            self.flows[handle.name] = handle
            return handle

        return decorator

    def serve(self, *deployments):
        self.served = deployments
