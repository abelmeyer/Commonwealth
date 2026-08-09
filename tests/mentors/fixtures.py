"""Shared fixtures for the mentors test suite."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from mentors.grammar import Hypothesis

# Clears the same D-057 200-char floor as tests/intake/manifest_fixtures.py's
# VALID_MECHANISM, and answers SPEC §7's two questions for THIS hypothesis
# (funding carry on perps), not a copy-pasted generic paragraph.
VALID_MECHANISM = (
    "Funding-rate carry: levered long speculators dominate perp open interest, "
    "so shorts are paid to absorb that imbalance. They keep paying because "
    "leveraged directional exposure is worth more to them than the funding "
    "cost, and the structural demand for leverage does not mean-revert on the "
    "horizon we trade. We are the counterparty supplying that leverage."
)

VALID_MECHANISM_RESPONSE = json.dumps({"mechanism": VALID_MECHANISM})


def hypothesis(**overrides: Any) -> Hypothesis:
    base = dict(
        name="funding_carry_xs_v3",
        signal_family="carry",
        universe="top100_perps",
        horizon="8h",
        conditioning_variable="funding_rate_percentile",
        sizing_scheme="vol_target_10pct",
        predicted_sign="positive",
        entry_rules="funding_rate > 90th pctile of trailing 30d",
        exit_rules="funding_rate < 50th pctile OR 8h elapsed",
        kill_criteria=({"dsr_below": 0.0}, {"pbo_above": 0.5}, {"live_dd_pct": 8}),
    )
    base.update(overrides)
    return Hypothesis(**base)


FIXED_NOW = datetime(2026, 8, 9, 6, 0, 0)
FIXED_CREATED = date(2026, 8, 9)
