"""Hypothesis configuration for the property suite (Track AM).

Two settings profiles, and the difference between them is the whole
cost/thoroughness trade:

* ``ci`` (default) — modest example counts and ``derandomize=True``. Every run
  draws the same inputs from the same seed, so this suite cannot start failing
  on an unrelated pull request because hypothesis happened to roll a new input
  that day. A merge gate that goes red at random gets ignored, and an ignored
  gate is worse than no gate. The cost is real and worth stating plainly: a
  deterministic suite only ever finds what its seed finds.
* ``hunt`` — large example counts, randomized. This is where new counterexamples
  actually come from. Run it deliberately, not on every commit:

      HYPOTHESIS_PROFILE=hunt python -m pytest tests/property -q

  ``--hypothesis-profile=hunt`` works too; the plugin applies the command-line
  choice after this file is imported, so it wins over the env var.

``deadline=None`` in both profiles is deliberate and is the charter's
requirement: hypothesis's per-example deadline measures wall-clock time, so on a
loaded CI runner a slow example raises ``DeadlineExceeded`` and reports as a
FAILED property. That failure would look exactly like a real counterexample and
would be triaged like one. These properties are about correctness, never about
latency, so the deadline is off and slowness is left to the CI job timeout,
which cannot be mistaken for a falsified invariant.
"""
from __future__ import annotations

import os

try:  # hypothesis is optional — see requirements-property.txt for why.
    from hypothesis import HealthCheck, settings
except ImportError:  # pragma: no cover - exercised by CI until the req is wired
    settings = None
else:
    settings.register_profile(
        "ci",
        max_examples=40,
        deadline=None,
        derandomize=True,
        print_blob=True,
        suppress_health_check=[HealthCheck.too_slow],
    )
    settings.register_profile(
        "hunt",
        max_examples=1000,
        deadline=None,
        derandomize=False,
        print_blob=True,
        suppress_health_check=[HealthCheck.too_slow],
    )
    settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))


def pytest_configure(config):
    """Register the suite's marker so ``-m property`` selects exactly this dir."""
    config.addinivalue_line(
        "markers",
        "property: hypothesis property-based test (tests/property, Track AM)",
    )
