"""Shared builders for the allocator suite.

The ``requires_cvxpy`` marker is registered here rather than in the repo-root
``pytest.ini`` because Track AB owns ``allocator/`` and ``tests/allocator/``
only. Registering it locally keeps the marker real (no ``PytestUnknownMark``
warning) without a worker session editing shared configuration.

Per D-088 this suite is deliberately split: everything that needs only numpy
runs in CI, and only ``test_cvar.py`` skips when cvxpy is absent. A module-level
``importorskip`` on the whole package would have hidden the risk-parity
baseline, the ladder and the regime gate behind a dependency none of them use.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import List, Sequence

import pytest

from allocator import LiveReturnObservation, live_track_record

EPOCH = _dt.date(2026, 1, 1)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "requires_cvxpy: test needs cvxpy from requirements-allocator.txt; skipped in CI (D-088)",
    )


def observations(
    returns: "Sequence[float]", start: _dt.date = EPOCH, pod: str = "pod", step_days: int = 1
) -> "List[LiveReturnObservation]":
    """Settled daily observations from a plain list of returns."""
    return [
        LiveReturnObservation(
            start + _dt.timedelta(days=i * step_days), float(r), f"recon-{pod}-{i}"
        )
        for i, r in enumerate(returns)
    ]


def track(returns: "Sequence[float]", pod: str = "pod", start: _dt.date = EPOCH, periods_per_year: int = 252):
    """A LiveTrackRecord from a plain list of returns."""
    return live_track_record(pod, observations(returns, start=start, pod=pod), periods_per_year)


def deterministic_returns(n: int, mean: float, vol: float, phase: float = 0.0) -> "List[float]":
    """A reproducible return series with an exactly controllable mean.

    Deterministic on purpose: a seeded RNG still makes an assertion depend on
    a specific numpy version's stream, and every closed-form test in this suite
    wants inputs whose statistics are known exactly rather than approximately.
    The sine term is mean-zero over a whole number of cycles, so the sample mean
    is ``mean`` to floating-point precision when ``n`` covers full cycles.
    """
    return [mean + vol * math.sin(2.0 * math.pi * (i + phase) / 4.0) for i in range(n)]


@pytest.fixture()
def three_pods():
    """Three uncorrelated-by-construction pods with distinct volatilities."""
    return [
        track(deterministic_returns(120, 0.0006, 0.004, phase=0.0), pod="pod-a"),
        track(deterministic_returns(120, 0.0004, 0.008, phase=1.0), pod="pod-b"),
        track(deterministic_returns(120, 0.0005, 0.012, phase=2.0), pod="pod-c"),
    ]
