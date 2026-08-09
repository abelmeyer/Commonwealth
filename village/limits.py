"""The account-wide risk limits the gate reads (SPEC §12 risk layer).

The mandate (:mod:`village.mandate`) is per pod and is the *outer* boundary a
human committed for that strategy. This file is the *account* boundary — max
gross, per-name max, max daily loss, data staleness — and it binds every pod at
once. The gate enforces ``min(mandate, risk)`` wherever both speak to the same
quantity, so neither file can be edited to widen the other.

**This module does not own ``risk.yaml``.** SPEC §12 places that file under the
live risk layer, outside this package's charter; ``village`` only *reads* it,
and every entry point takes the path as an argument. If the file is absent —
which it is today — the gate denies with ``risk_config_missing``. That is the
correct behaviour, not a gap: a pre-trade gate with no risk configuration to
check against has nothing to enforce, and "nothing to enforce" must never read
as "nothing objected". ``village/examples/risk.example.yaml`` shows the shape.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Union

from village._load import check_keys, positive_number, read_mapping
from village.errors import RiskLimitsError

RISK_LIMIT_FIELDS = (
    "max_order_notional",
    "max_position_notional",
    "max_gross_notional",
    "max_net_notional",
    "max_daily_loss",
    "max_snapshot_age_seconds",
)


@dataclass(frozen=True)
class RiskLimits:
    """Account-wide hard limits. Non-LLM, non-overridable (CLAUDE.md).

    ``max_snapshot_age_seconds`` is the staleness kill from SPEC §12: a
    portfolio snapshot older than this cannot be used to prove a limit is
    respected, so orders judged against it are denied.
    """

    max_order_notional: float
    max_position_notional: float
    max_gross_notional: float
    max_net_notional: float
    max_daily_loss: float
    max_snapshot_age_seconds: float
    source_path: str = ""


def load_risk_limits(path: Union[str, Path]) -> RiskLimits:
    """Load and fully validate the risk limits at *path*.

    Same strictness as the mandate: missing file, bad YAML, non-mapping,
    missing field, unknown field, non-numeric, non-finite, or non-positive
    value all raise :class:`~village.errors.RiskLimitsError`.
    """
    mapping, errors = read_mapping(path)
    if errors:
        raise RiskLimitsError(path, errors)

    errors = check_keys(mapping, RISK_LIMIT_FIELDS)
    values = {
        field: positive_number(mapping, field, errors) for field in RISK_LIMIT_FIELDS
    }

    if errors:
        raise RiskLimitsError(path, errors)

    return RiskLimits(source_path=str(path), **values)
