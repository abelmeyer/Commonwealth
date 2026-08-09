"""Victors' Village — the four operating safety primitives (SPEC §12, D-030).

D-030 adopted a safety model into the Victors' Village spec and specified it
against the CLAUDE.md hard invariants. This package is that model, and only
that model:

1. **The mandate** (:mod:`village.mandate`) — a user-committed, per-pod limit
   file the system cannot exceed: symbol universe, order size, position,
   gross/net exposure, daily loss cap. Loaded and fully validated, or rejected.
2. **The filesystem kill switch** (:mod:`village.killswitch`) — the presence of
   a designated file halts all trading. Deliberately simple, so it works when
   everything else is broken; checked on every gate call; unreadable means
   engaged.
3. **The fail-closed pre-trade gate** (:mod:`village.gate`) — every proposed
   order judged against mandate + risk limits + kill switch, where any error,
   missing config or unreachable dependency DENIES. An allow is derived from
   every required check having run and passed, never assigned.
4. **The audit ledger** (:mod:`village.ledger`) — an append-only, hash-chained
   record of every gate decision and its reason.

**What this package cannot do.** It holds no credentials, opens no sockets,
imports no exchange client, and has no code path that transmits anything
anywhere. The gate's output is a :class:`~village.decision.Decision` object;
acting on one is the job of an execution shell that does not exist yet, and
when it does, this package will still only ever say no.
``tests/village/test_no_execution_capability.py`` enforces that by scanning
every module for network, subprocess, and order-transmission calls, and proves
the scan can fail by planting a violation in a throwaway copy of the source.

No live-trading flag is set anywhere here; nothing here connects to an
exchange (CLAUDE.md hard safety invariants).
"""
from __future__ import annotations

from village.decision import (
    REQUIRED_CHECKS,
    CheckResult,
    Decision,
)
from village.errors import (
    LedgerError,
    LedgerTampered,
    MandateError,
    RiskLimitsError,
    VillageError,
)
from village.gate import PreTradeGate
from village.killswitch import DEFAULT_KILL_SWITCH_PATH, KillSwitch, KillSwitchState
from village.ledger import AuditLedger, LedgerEntry, LedgerVerification
from village.limits import RiskLimits, load_risk_limits
from village.mandate import Mandate, load_mandate
from village.orders import (
    BUY,
    SELL,
    PortfolioSnapshot,
    PositionSource,
    ProposedOrder,
    StaticPositionSource,
)

__all__ = [
    "AuditLedger",
    "BUY",
    "CheckResult",
    "DEFAULT_KILL_SWITCH_PATH",
    "Decision",
    "KillSwitch",
    "KillSwitchState",
    "LedgerEntry",
    "LedgerError",
    "LedgerTampered",
    "LedgerVerification",
    "Mandate",
    "MandateError",
    "PortfolioSnapshot",
    "PositionSource",
    "PreTradeGate",
    "ProposedOrder",
    "REQUIRED_CHECKS",
    "RiskLimits",
    "RiskLimitsError",
    "SELL",
    "StaticPositionSource",
    "VillageError",
    "load_mandate",
    "load_risk_limits",
]
