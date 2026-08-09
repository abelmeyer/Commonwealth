"""What the gate returns, and why an ALLOW is structurally hard to produce.

The failure mode this module is built against is the one that kills trading
systems: a check that silently does not run, and an ``allowed`` flag that was
initialised to ``True`` and never got flipped. So :class:`Decision` does not
*store* an allow/deny bit at all. ``allowed`` is derived, and it is true only
when **both**:

* no check produced a denial, **and**
* the set of checks that actually ran equals :data:`REQUIRED_CHECKS`.

That second clause is the one that matters. A check that raised, was skipped
by an early return, or was renamed in a refactor does not appear in the
executed set, so the decision cannot be an allow — the absence of an objection
is not an approval. Adding a check to ``REQUIRED_CHECKS`` without wiring it up
turns every decision into a DENY, which is the correct direction for that
mistake to fail in.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Optional, Tuple

# ------------------------------------------------------------------ checks

CHECK_KILL_SWITCH = "kill_switch"
CHECK_ORDER_WELLFORMED = "order_wellformed"
CHECK_MANDATE_LOADED = "mandate_loaded"
CHECK_RISK_LIMITS_LOADED = "risk_limits_loaded"
CHECK_POD_AUTHORISED = "pod_authorised"
CHECK_INSTRUMENT_IN_UNIVERSE = "instrument_in_universe"
CHECK_ORDER_SIZE = "order_size"
CHECK_POSITION_SOURCE = "position_source"
CHECK_POSITION_LIMIT = "position_limit"
CHECK_GROSS_EXPOSURE = "gross_exposure"
CHECK_NET_EXPOSURE = "net_exposure"
CHECK_DAILY_LOSS = "daily_loss"

#: Every check that must run and pass for an order to be allowed. Order here is
#: the order the gate runs them in; the kill switch is first, always.
REQUIRED_CHECKS = (
    CHECK_KILL_SWITCH,
    CHECK_ORDER_WELLFORMED,
    CHECK_MANDATE_LOADED,
    CHECK_RISK_LIMITS_LOADED,
    CHECK_POD_AUTHORISED,
    CHECK_INSTRUMENT_IN_UNIVERSE,
    CHECK_ORDER_SIZE,
    CHECK_POSITION_SOURCE,
    CHECK_POSITION_LIMIT,
    CHECK_GROSS_EXPOSURE,
    CHECK_NET_EXPOSURE,
    CHECK_DAILY_LOSS,
)

REQUIRED_CHECK_SET: "FrozenSet[str]" = frozenset(REQUIRED_CHECKS)

# ------------------------------------------------------------ denial codes

KILL_SWITCH_ENGAGED = "kill_switch_engaged"
MALFORMED_ORDER = "malformed_order"
MANDATE_MISSING = "mandate_missing"
MANDATE_INVALID = "mandate_invalid"
RISK_CONFIG_MISSING = "risk_config_missing"
RISK_CONFIG_INVALID = "risk_config_invalid"
POD_NOT_AUTHORISED = "pod_not_authorised"
INSTRUMENT_NOT_IN_MANDATE = "instrument_not_in_mandate"
ORDER_SIZE_EXCEEDED = "order_size_exceeded"
ORDER_NOTIONAL_EXCEEDED = "order_notional_exceeded"
POSITION_SOURCE_UNAVAILABLE = "position_source_unavailable"
POSITION_DATA_STALE = "position_data_stale"
POSITION_DATA_UNUSABLE = "position_data_unusable"
POSITION_LIMIT_EXCEEDED = "position_limit_exceeded"
POSITION_NOTIONAL_EXCEEDED = "position_notional_exceeded"
GROSS_LIMIT_EXCEEDED = "gross_limit_exceeded"
NET_LIMIT_EXCEEDED = "net_limit_exceeded"
DAILY_LOSS_LIMIT_REACHED = "daily_loss_limit_reached"
AUDIT_UNAVAILABLE = "audit_unavailable"
INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True)
class CheckResult:
    """One check's verdict. ``passed=False`` requires a code and a detail."""

    name: str
    passed: bool
    code: str = ""
    detail: str = ""

    def as_dict(self) -> "Dict[str, Any]":
        return {
            "name": self.name,
            "passed": self.passed,
            "code": self.code,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Decision:
    """The gate's verdict on one proposed order."""

    order_id: str
    pod_id: str
    instrument: str
    side: str
    quantity: float
    limit_price: float
    decided_at: str
    checks: "Tuple[CheckResult, ...]" = ()
    ledger_seq: "Optional[int]" = None

    @property
    def executed_checks(self) -> "FrozenSet[str]":
        return frozenset(check.name for check in self.checks)

    @property
    def failures(self) -> "Tuple[CheckResult, ...]":
        return tuple(check for check in self.checks if not check.passed)

    @property
    def allowed(self) -> bool:
        """True only when every required check ran and none objected."""
        if self.failures:
            return False
        return self.executed_checks == REQUIRED_CHECK_SET

    @property
    def denied(self) -> bool:
        return not self.allowed

    @property
    def codes(self) -> "Tuple[str, ...]":
        """Denial codes, in the order the checks ran.

        A denial with an empty ``codes`` tuple means required checks did not
        run at all — reported as :data:`INTERNAL_ERROR` so the ledger never
        carries a deny with no stated reason.
        """
        codes = tuple(check.code for check in self.failures if check.code)
        if codes:
            return codes
        return () if self.allowed else (INTERNAL_ERROR,)

    @property
    def reason(self) -> str:
        if self.allowed:
            return "allowed: every required check passed"
        details = [
            f"{check.name}: {check.code} — {check.detail}" for check in self.failures
        ] or [
            "required checks did not complete: "
            + ", ".join(sorted(REQUIRED_CHECK_SET - self.executed_checks))
        ]
        return "; ".join(details)

    def as_record(self) -> "Dict[str, Any]":
        """The audit-ledger payload. Plain JSON types only."""
        return {
            "kind": "gate_decision",
            "decided_at": self.decided_at,
            "order_id": self.order_id,
            "pod_id": self.pod_id,
            "instrument": self.instrument,
            "side": self.side,
            "quantity": _jsonable(self.quantity),
            "limit_price": _jsonable(self.limit_price),
            "allowed": self.allowed,
            "codes": list(self.codes),
            "reason": self.reason,
            "checks": [check.as_dict() for check in self.checks],
            "checks_missing": sorted(REQUIRED_CHECK_SET - self.executed_checks),
        }


def _jsonable(value: Any) -> Any:
    """Numbers that JSON cannot represent (NaN, ±inf) become their repr.

    A malformed order is exactly the case the ledger most needs to record, and
    ``json.dumps(..., allow_nan=False)`` would refuse to write it. Stringifying
    keeps the record writable and keeps the bad value visible.
    """
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return repr(value)
        return value
    if isinstance(value, (int, str, bool)) or value is None:
        return value
    return repr(value)
