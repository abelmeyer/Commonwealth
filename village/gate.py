"""Primitive 3 — the fail-closed pre-trade gate.

SPEC §12 / D-030: "a **fail-closed pre-trade gate** — any check that errors
blocks the order, never passes it."

Every proposed order is judged against the kill switch, the pod's mandate, the
account-wide risk limits, and the current book, and the judgement is written to
the audit ledger. The gate places nothing, cancels nothing, and talks to no
exchange; it returns a :class:`~village.decision.Decision` and its caller — the
execution shell, which does not exist yet — is the only thing that could act on
one.

**How "fail-closed" is actually achieved here**, since asserting it is easy and
building it is not:

* An ALLOW is *derived*, never assigned. ``Decision.allowed`` is true only if
  every check in ``REQUIRED_CHECKS`` ran and none objected (see
  :mod:`village.decision`). Every early return in this module therefore denies
  by construction, because it leaves required checks unexecuted. There is no
  ``allowed = True`` anywhere to get stranded by a refactor.
* :meth:`PreTradeGate.evaluate` cannot raise. Anything unexpected — a broken
  position service, a bug in this file, a limits file that changed shape under
  us — lands in a blanket handler that returns a denial carrying
  ``internal_error``. A caller that wraps the gate in ``try/except`` and treats
  an exception as "no objection" is a real pattern in trading systems; there is
  nothing here for such a caller to catch.
* Config is re-read on **every** call — mandate and risk limits both. Caching
  the startup copy would mean a mandate deleted, truncated or corrupted at
  10:00 keeps authorising orders until the next restart. Re-reading costs a
  couple of small file reads per order and buys the property that the file on
  disk *is* the live limit. That is why ``load_mandate`` is cheap.
* The kill switch runs first, unconditionally, and short-circuits. Nothing
  computed later can overturn it, and no other failure can prevent it running.

The gate holds no state between calls beyond its paths and collaborators, so
two gates over the same files agree, and a restarted gate behaves identically
to one that has been up for a week.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple, Union

from village.decision import (
    AUDIT_UNAVAILABLE,
    CHECK_DAILY_LOSS,
    CHECK_GROSS_EXPOSURE,
    CHECK_INSTRUMENT_IN_UNIVERSE,
    CHECK_KILL_SWITCH,
    CHECK_MANDATE_LOADED,
    CHECK_NET_EXPOSURE,
    CHECK_ORDER_SIZE,
    CHECK_ORDER_WELLFORMED,
    CHECK_POD_AUTHORISED,
    CHECK_POSITION_LIMIT,
    CHECK_POSITION_SOURCE,
    CHECK_RISK_LIMITS_LOADED,
    DAILY_LOSS_LIMIT_REACHED,
    GROSS_LIMIT_EXCEEDED,
    INSTRUMENT_NOT_IN_MANDATE,
    INTERNAL_ERROR,
    KILL_SWITCH_ENGAGED,
    MALFORMED_ORDER,
    MANDATE_INVALID,
    MANDATE_MISSING,
    NET_LIMIT_EXCEEDED,
    ORDER_NOTIONAL_EXCEEDED,
    ORDER_SIZE_EXCEEDED,
    POD_NOT_AUTHORISED,
    POSITION_DATA_STALE,
    POSITION_DATA_UNUSABLE,
    POSITION_LIMIT_EXCEEDED,
    POSITION_NOTIONAL_EXCEEDED,
    POSITION_SOURCE_UNAVAILABLE,
    RISK_CONFIG_INVALID,
    RISK_CONFIG_MISSING,
    CheckResult,
    Decision,
)
from village.errors import MandateError, RiskLimitsError
from village.killswitch import KillSwitch
from village.ledger import AuditLedger
from village.limits import RiskLimits, load_risk_limits
from village.mandate import Mandate, load_mandate
from village.orders import SIDES, PortfolioSnapshot, PositionSource, ProposedOrder, signed_quantity

#: A snapshot timestamped further than this into the future indicates a clock
#: disagreement between us and the position service. We cannot tell which clock
#: is wrong, so we decline to use the snapshot.
FUTURE_SNAPSHOT_TOLERANCE_SECONDS = 5.0

#: Constructing an :class:`~village.orders.ProposedOrder` accepts any string;
#: this is the largest identifier the gate will judge. Unbounded identifiers go
#: straight into the audit ledger, where an operator has to read them.
MAX_IDENTIFIER_LENGTH = 256


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PreTradeGate:
    """Judge one proposed order against every hard limit. Never places it."""

    def __init__(
        self,
        mandate_path: "Union[str, Path]",
        risk_limits_path: "Union[str, Path]",
        kill_switch: KillSwitch,
        ledger: AuditLedger,
        positions: PositionSource,
        clock: "Optional[Callable[[], datetime]]" = None,
    ) -> None:
        self._mandate_path = Path(mandate_path)
        self._risk_limits_path = Path(risk_limits_path)
        self._kill_switch = kill_switch
        self._ledger = ledger
        self._positions = positions
        self._clock = clock or _utcnow

    # ------------------------------------------------------------ public API

    def evaluate(self, order: ProposedOrder) -> Decision:
        """Return a decision for *order*. Never raises, never allows on error."""
        try:
            decided_at = self._clock().isoformat()
        except Exception:  # pragma: no cover - a clock that raises is still a deny
            decided_at = ""

        try:
            checks = self._run_checks(order)
        except Exception as exc:  # noqa: BLE001 - the whole point is to catch everything
            checks = (
                CheckResult(
                    name=INTERNAL_ERROR,
                    passed=False,
                    code=INTERNAL_ERROR,
                    detail=f"{exc.__class__.__name__}: {exc}",
                ),
            )

        decision = Decision(
            order_id=_safe_str(getattr(order, "order_id", "")),
            pod_id=_safe_str(getattr(order, "pod_id", "")),
            instrument=_safe_str(getattr(order, "instrument", "")),
            side=_safe_str(getattr(order, "side", "")),
            quantity=getattr(order, "quantity", float("nan")),
            limit_price=getattr(order, "limit_price", float("nan")),
            decided_at=decided_at,
            checks=checks,
        )
        return self._record(decision)

    # -------------------------------------------------------------- recording

    def _record(self, decision: Decision) -> Decision:
        """Write the decision to the audit ledger.

        A decision that cannot be recorded is downgraded to a denial: an
        unauditable order is not an order this system is willing to authorise,
        and D-030's fourth primitive is not optional. The downgrade is itself
        written on a best-effort basis — if the ledger is unavailable it will
        fail too, and the deny still stands.
        """
        try:
            entry = self._ledger.append(decision.as_record())
        except Exception as exc:  # noqa: BLE001 - LedgerError and anything else alike
            downgraded = Decision(
                order_id=decision.order_id,
                pod_id=decision.pod_id,
                instrument=decision.instrument,
                side=decision.side,
                quantity=decision.quantity,
                limit_price=decision.limit_price,
                decided_at=decision.decided_at,
                checks=decision.checks
                + (
                    CheckResult(
                        name="audit_ledger",
                        passed=False,
                        code=AUDIT_UNAVAILABLE,
                        detail=f"decision could not be recorded: {exc.__class__.__name__}: {exc}",
                    ),
                ),
            )
            try:
                self._ledger.append(downgraded.as_record())
            except Exception:  # noqa: BLE001 - best effort; the deny stands regardless
                pass
            return downgraded

        return Decision(
            order_id=decision.order_id,
            pod_id=decision.pod_id,
            instrument=decision.instrument,
            side=decision.side,
            quantity=decision.quantity,
            limit_price=decision.limit_price,
            decided_at=decision.decided_at,
            checks=decision.checks,
            ledger_seq=entry.seq,
        )

    # ----------------------------------------------------------- check chain

    def _run_checks(self, order: ProposedOrder) -> "Tuple[CheckResult, ...]":
        """Run the checks in order, stopping at the first that fails.

        Stopping early is safe *because* an allow requires the full required
        set: every early return is a denial. It is also correct — a size limit
        cannot be checked against a mandate that would not load, and inventing
        an answer for it would put a fabricated PASS in the audit record.
        """
        checks: "List[CheckResult]" = []

        kill = self._check_kill_switch()
        checks.append(kill)
        if not kill.passed:
            # Halt means halt. Nothing below can overturn this, so nothing
            # below runs — including anything that might itself misbehave.
            return tuple(checks)

        wellformed = _check_order_wellformed(order)
        checks.append(wellformed)
        if not wellformed.passed:
            return tuple(checks)

        mandate_check, mandate = self._load_mandate()
        checks.append(mandate_check)
        if mandate is None:
            return tuple(checks)

        risk_check, risk = self._load_risk_limits()
        checks.append(risk_check)
        if risk is None:
            return tuple(checks)

        pod = _check_pod_authorised(order, mandate)
        checks.append(pod)
        if not pod.passed:
            return tuple(checks)

        universe = _check_instrument_in_universe(order, mandate)
        checks.append(universe)
        if not universe.passed:
            return tuple(checks)

        size = _check_order_size(order, mandate, risk)
        checks.append(size)
        if not size.passed:
            return tuple(checks)

        source_check, snapshot = self._load_snapshot(order, risk)
        checks.append(source_check)
        if snapshot is None:
            return tuple(checks)

        book = _project_book(order, snapshot)
        if book.error is not None:
            checks.append(book.error)
            return tuple(checks)

        checks.append(_check_position_limit(order, mandate, risk, book))
        checks.append(_check_gross_exposure(mandate, risk, book))
        checks.append(_check_net_exposure(mandate, risk, book))
        checks.append(_check_daily_loss(mandate, risk, snapshot))
        return tuple(checks)

    # ------------------------------------------------------- individual checks

    def _check_kill_switch(self) -> CheckResult:
        try:
            state = self._kill_switch.state()
        except Exception as exc:  # noqa: BLE001 - an unreadable switch is engaged
            return CheckResult(
                name=CHECK_KILL_SWITCH,
                passed=False,
                code=KILL_SWITCH_ENGAGED,
                detail=f"kill switch check raised {exc.__class__.__name__}: {exc} — treating as engaged",
            )
        if state.engaged:
            detail = state.reason or "kill switch engaged"
            if state.note:
                detail = f"{detail} (note: {state.note[:200]})"
            return CheckResult(
                name=CHECK_KILL_SWITCH,
                passed=False,
                code=KILL_SWITCH_ENGAGED,
                detail=f"{detail} [{state.path}]",
            )
        return CheckResult(name=CHECK_KILL_SWITCH, passed=True, detail=f"clear [{state.path}]")

    def _load_mandate(self) -> "Tuple[CheckResult, Optional[Mandate]]":
        try:
            mandate = load_mandate(self._mandate_path)
        except MandateError as exc:
            missing = any("does not exist" in error for error in exc.errors)
            return (
                CheckResult(
                    name=CHECK_MANDATE_LOADED,
                    passed=False,
                    code=MANDATE_MISSING if missing else MANDATE_INVALID,
                    detail=str(exc),
                ),
                None,
            )
        except Exception as exc:  # noqa: BLE001
            return (
                CheckResult(
                    name=CHECK_MANDATE_LOADED,
                    passed=False,
                    code=MANDATE_INVALID,
                    detail=f"{exc.__class__.__name__}: {exc}",
                ),
                None,
            )
        return (
            CheckResult(
                name=CHECK_MANDATE_LOADED,
                passed=True,
                detail=f"mandate for {mandate.pod_id} loaded from {self._mandate_path}",
            ),
            mandate,
        )

    def _load_risk_limits(self) -> "Tuple[CheckResult, Optional[RiskLimits]]":
        try:
            risk = load_risk_limits(self._risk_limits_path)
        except RiskLimitsError as exc:
            missing = any("does not exist" in error for error in exc.errors)
            return (
                CheckResult(
                    name=CHECK_RISK_LIMITS_LOADED,
                    passed=False,
                    code=RISK_CONFIG_MISSING if missing else RISK_CONFIG_INVALID,
                    detail=str(exc),
                ),
                None,
            )
        except Exception as exc:  # noqa: BLE001
            return (
                CheckResult(
                    name=CHECK_RISK_LIMITS_LOADED,
                    passed=False,
                    code=RISK_CONFIG_INVALID,
                    detail=f"{exc.__class__.__name__}: {exc}",
                ),
                None,
            )
        return (
            CheckResult(
                name=CHECK_RISK_LIMITS_LOADED,
                passed=True,
                detail=f"risk limits loaded from {self._risk_limits_path}",
            ),
            risk,
        )

    def _load_snapshot(
        self, order: ProposedOrder, risk: RiskLimits
    ) -> "Tuple[CheckResult, Optional[PortfolioSnapshot]]":
        def fail(code: str, detail: str) -> "Tuple[CheckResult, None]":
            return (
                CheckResult(name=CHECK_POSITION_SOURCE, passed=False, code=code, detail=detail),
                None,
            )

        try:
            snapshot = self._positions.snapshot(order.pod_id)
        except Exception as exc:  # noqa: BLE001
            return fail(
                POSITION_SOURCE_UNAVAILABLE,
                f"position source raised {exc.__class__.__name__}: {exc}",
            )

        if not isinstance(snapshot, PortfolioSnapshot):
            return fail(
                POSITION_SOURCE_UNAVAILABLE,
                f"position source returned {type(snapshot).__name__}, expected PortfolioSnapshot",
            )
        if snapshot.pod_id != order.pod_id:
            return fail(
                POSITION_SOURCE_UNAVAILABLE,
                f"snapshot is for pod {snapshot.pod_id!r}, order is for {order.pod_id!r}",
            )
        if not isinstance(snapshot.as_of, datetime) or snapshot.as_of.tzinfo is None:
            return fail(
                POSITION_DATA_STALE,
                f"snapshot timestamp {snapshot.as_of!r} is not timezone-aware, so its age is unknowable",
            )

        try:
            age = (self._clock() - snapshot.as_of).total_seconds()
        except Exception as exc:  # noqa: BLE001
            return fail(POSITION_DATA_STALE, f"snapshot age could not be computed: {exc}")

        if age > risk.max_snapshot_age_seconds:
            return fail(
                POSITION_DATA_STALE,
                f"snapshot is {age:.3f}s old, limit is {risk.max_snapshot_age_seconds}s",
            )
        if age < -FUTURE_SNAPSHOT_TOLERANCE_SECONDS:
            return fail(
                POSITION_DATA_STALE,
                f"snapshot is dated {-age:.3f}s in the future — clock disagreement, refusing to use it",
            )

        return (
            CheckResult(
                name=CHECK_POSITION_SOURCE,
                passed=True,
                detail=f"snapshot {age:.3f}s old, {len(snapshot.positions)} position(s)",
            ),
            snapshot,
        )


# ---------------------------------------------------------------- free checks


def _safe_str(value: object) -> str:
    return value if isinstance(value, str) else repr(value)


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _check_order_wellformed(order: ProposedOrder) -> CheckResult:
    """Reject anything a limit comparison could not honestly be run against.

    The NaN case is the one worth spelling out: every comparison against NaN is
    ``False``, so ``quantity > max_order_size`` is ``False`` for a NaN quantity
    and a naive size check *passes* it. Non-finite values are rejected here,
    before any limit is compared.
    """
    errors = []
    if not isinstance(order, ProposedOrder):
        return CheckResult(
            name=CHECK_ORDER_WELLFORMED,
            passed=False,
            code=MALFORMED_ORDER,
            detail=f"expected a ProposedOrder, got {type(order).__name__}",
        )
    for field_name in ("order_id", "pod_id", "instrument"):
        value = getattr(order, field_name)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field_name} must be a non-empty string, got {value!r}")
        elif len(value) > MAX_IDENTIFIER_LENGTH:
            errors.append(f"{field_name} is {len(value)} characters, over the {MAX_IDENTIFIER_LENGTH} cap")
    if order.side not in SIDES:
        errors.append(f"side must be one of {SIDES}, got {order.side!r}")
    for field_name in ("quantity", "limit_price"):
        value = getattr(order, field_name)
        if not _finite(value):
            errors.append(f"{field_name} must be a finite number, got {value!r}")
        elif float(value) <= 0:
            errors.append(f"{field_name} must be greater than zero, got {value!r}")
    if errors:
        return CheckResult(
            name=CHECK_ORDER_WELLFORMED,
            passed=False,
            code=MALFORMED_ORDER,
            detail="; ".join(errors),
        )
    return CheckResult(name=CHECK_ORDER_WELLFORMED, passed=True, detail="order is well formed")


def _check_pod_authorised(order: ProposedOrder, mandate: Mandate) -> CheckResult:
    if order.pod_id != mandate.pod_id:
        return CheckResult(
            name=CHECK_POD_AUTHORISED,
            passed=False,
            code=POD_NOT_AUTHORISED,
            detail=f"order is for pod {order.pod_id!r}, mandate authorises {mandate.pod_id!r}",
        )
    return CheckResult(name=CHECK_POD_AUTHORISED, passed=True, detail=f"pod {mandate.pod_id}")


def _check_instrument_in_universe(order: ProposedOrder, mandate: Mandate) -> CheckResult:
    if not mandate.covers(order.instrument):
        return CheckResult(
            name=CHECK_INSTRUMENT_IN_UNIVERSE,
            passed=False,
            code=INSTRUMENT_NOT_IN_MANDATE,
            detail=(
                f"{order.instrument!r} is not in the mandate universe "
                f"({', '.join(mandate.instruments)})"
            ),
        )
    return CheckResult(
        name=CHECK_INSTRUMENT_IN_UNIVERSE, passed=True, detail=f"{order.instrument} is in universe"
    )


def _check_order_size(order: ProposedOrder, mandate: Mandate, risk: RiskLimits) -> CheckResult:
    quantity = float(order.quantity)
    notional = quantity * float(order.limit_price)
    if quantity > mandate.max_order_size:
        return CheckResult(
            name=CHECK_ORDER_SIZE,
            passed=False,
            code=ORDER_SIZE_EXCEEDED,
            detail=f"quantity {quantity} exceeds mandate max_order_size {mandate.max_order_size}",
        )
    notional_cap = min(mandate.max_order_notional, risk.max_order_notional)
    if notional > notional_cap:
        binding = "mandate" if mandate.max_order_notional <= risk.max_order_notional else "risk limits"
        return CheckResult(
            name=CHECK_ORDER_SIZE,
            passed=False,
            code=ORDER_NOTIONAL_EXCEEDED,
            detail=f"order notional {notional} exceeds {binding} cap {notional_cap}",
        )
    return CheckResult(
        name=CHECK_ORDER_SIZE, passed=True, detail=f"quantity {quantity}, notional {notional}"
    )


class _ProjectedBook:
    """The book as it would be if this order filled completely.

    Assuming a full fill is the conservative reading of a *pre-trade* check:
    the order could fill entirely, so the limits must hold if it does.
    """

    __slots__ = ("positions", "marks", "gross", "net", "position_after", "mark", "error")

    def __init__(self) -> None:
        self.positions: "Dict[str, float]" = {}
        self.marks: "Dict[str, float]" = {}
        self.gross = 0.0
        self.net = 0.0
        self.position_after = 0.0
        self.mark = 0.0
        self.error: "Optional[CheckResult]" = None


def _project_book(order: ProposedOrder, snapshot: PortfolioSnapshot) -> _ProjectedBook:
    """Apply the order to the snapshot, or explain why we cannot.

    Every unusable input is an error, never a zero. A missing mark means gross
    exposure is unknown; treating unknown exposure as no exposure is the exact
    shape of the bug this whole package exists to prevent.
    """
    book = _ProjectedBook()

    def fail(detail: str) -> _ProjectedBook:
        book.error = CheckResult(
            name=CHECK_POSITION_LIMIT,
            passed=False,
            code=POSITION_DATA_UNUSABLE,
            detail=detail,
        )
        return book

    try:
        positions = dict(snapshot.positions)
        marks = dict(snapshot.marks)
    except Exception as exc:  # noqa: BLE001
        return fail(f"snapshot positions/marks are not mappings: {exc}")

    for instrument, quantity in positions.items():
        if not isinstance(instrument, str):
            return fail(f"position key {instrument!r} is not a string")
        if not _finite(quantity):
            return fail(f"position for {instrument!r} is not a finite number: {quantity!r}")

    for instrument, mark in marks.items():
        if not _finite(mark) or float(mark) <= 0:
            return fail(f"mark for {instrument!r} is not a positive finite number: {mark!r}")

    limit_price = float(order.limit_price)
    order_mark = max(float(marks.get(order.instrument, limit_price)), limit_price)
    marks[order.instrument] = order_mark

    delta = signed_quantity(order)
    positions[order.instrument] = float(positions.get(order.instrument, 0.0)) + delta

    missing_marks = sorted(
        instrument
        for instrument, quantity in positions.items()
        if float(quantity) != 0.0 and instrument not in marks
    )
    if missing_marks:
        return fail(
            "no mark for held instrument(s) "
            + ", ".join(missing_marks)
            + " — exposure cannot be computed"
        )

    gross = 0.0
    net = 0.0
    for instrument, quantity in positions.items():
        quantity = float(quantity)
        if quantity == 0.0:
            continue
        value = quantity * float(marks[instrument])
        gross += abs(value)
        net += value

    if not math.isfinite(gross) or not math.isfinite(net):
        return fail(f"projected exposure is not finite (gross={gross}, net={net})")

    book.positions = {k: float(v) for k, v in positions.items()}
    book.marks = {k: float(v) for k, v in marks.items()}
    book.gross = gross
    book.net = net
    book.position_after = float(positions[order.instrument])
    book.mark = order_mark
    return book


def _check_position_limit(
    order: ProposedOrder, mandate: Mandate, risk: RiskLimits, book: _ProjectedBook
) -> CheckResult:
    after = abs(book.position_after)
    if after > mandate.max_position:
        return CheckResult(
            name=CHECK_POSITION_LIMIT,
            passed=False,
            code=POSITION_LIMIT_EXCEEDED,
            detail=(
                f"post-trade position {book.position_after} in {order.instrument} exceeds "
                f"mandate max_position {mandate.max_position}"
            ),
        )
    notional_after = after * book.mark
    if notional_after > risk.max_position_notional:
        return CheckResult(
            name=CHECK_POSITION_LIMIT,
            passed=False,
            code=POSITION_NOTIONAL_EXCEEDED,
            detail=(
                f"post-trade position notional {notional_after} in {order.instrument} exceeds "
                f"risk max_position_notional {risk.max_position_notional}"
            ),
        )
    return CheckResult(
        name=CHECK_POSITION_LIMIT,
        passed=True,
        detail=f"post-trade position {book.position_after} ({notional_after} notional)",
    )


def _check_gross_exposure(mandate: Mandate, risk: RiskLimits, book: _ProjectedBook) -> CheckResult:
    cap = min(mandate.max_gross_notional, risk.max_gross_notional)
    if book.gross > cap:
        binding = "mandate" if mandate.max_gross_notional <= risk.max_gross_notional else "risk limits"
        return CheckResult(
            name=CHECK_GROSS_EXPOSURE,
            passed=False,
            code=GROSS_LIMIT_EXCEEDED,
            detail=f"post-trade gross {book.gross} exceeds {binding} cap {cap}",
        )
    return CheckResult(
        name=CHECK_GROSS_EXPOSURE, passed=True, detail=f"post-trade gross {book.gross} (cap {cap})"
    )


def _check_net_exposure(mandate: Mandate, risk: RiskLimits, book: _ProjectedBook) -> CheckResult:
    cap = min(mandate.max_net_notional, risk.max_net_notional)
    if abs(book.net) > cap:
        binding = "mandate" if mandate.max_net_notional <= risk.max_net_notional else "risk limits"
        return CheckResult(
            name=CHECK_NET_EXPOSURE,
            passed=False,
            code=NET_LIMIT_EXCEEDED,
            detail=f"post-trade net {book.net} exceeds {binding} cap {cap}",
        )
    return CheckResult(
        name=CHECK_NET_EXPOSURE, passed=True, detail=f"post-trade net {book.net} (cap {cap})"
    )


def _check_daily_loss(
    mandate: Mandate, risk: RiskLimits, snapshot: PortfolioSnapshot
) -> CheckResult:
    pnl = snapshot.realized_pnl_today
    if not _finite(pnl):
        return CheckResult(
            name=CHECK_DAILY_LOSS,
            passed=False,
            code=POSITION_DATA_UNUSABLE,
            detail=f"realized_pnl_today is not a finite number: {pnl!r}",
        )
    pnl = float(pnl)
    cap = min(mandate.max_daily_loss, risk.max_daily_loss)
    if pnl <= -cap:
        binding = "mandate" if mandate.max_daily_loss <= risk.max_daily_loss else "risk limits"
        return CheckResult(
            name=CHECK_DAILY_LOSS,
            passed=False,
            code=DAILY_LOSS_LIMIT_REACHED,
            detail=f"realised P&L today {pnl} is at or beyond the {binding} daily loss cap -{cap}",
        )
    return CheckResult(
        name=CHECK_DAILY_LOSS, passed=True, detail=f"realised P&L today {pnl} (cap -{cap})"
    )
