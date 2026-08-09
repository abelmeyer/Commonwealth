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


class FakePrefect(SimpleNamespace):
    """Minimal stand-in for the ``prefect`` module: just enough of ``flow``
    and ``.to_deployment(...)`` for flows.deploy.build_deployments to be
    exercised without the real dependency installed.
    """

    def __init__(self):
        super().__init__()
        self.served = None

    def flow(self, name=None, **_kwargs):
        def decorator(fn):
            return _FakeFlowHandle(name or fn.__name__, fn)

        return decorator

    def serve(self, *deployments):
        self.served = deployments
