---
title: Victors' Village — operating safety primitives
date: 2026-08-09
status: build-only
related: [SPEC-12, D-030, D-019, D-045]
---

# `village/` — the four safety primitives (SPEC §12, D-030)

This package is the **defensive** half of the Victors' Village. It decides
whether a proposed order is permitted and writes that decision down. It has no
way to place one.

| # | Primitive | Module | One-line job |
|---|---|---|---|
| 1 | Mandate | `village/mandate.py` | Load and validate a per-pod limit file, or reject it |
| 2 | Kill switch | `village/killswitch.py` | If a designated file exists, halt everything |
| 3 | Pre-trade gate | `village/gate.py` | Judge every order; any error denies |
| 4 | Audit ledger | `village/ledger.py` | Append-only, hash-chained record of every decision |

## In plain English

A **mandate** is a note a human writes and commits to the repo saying "this
strategy may trade these two instruments, in sizes no bigger than this, holding
no more than that." The software reads it before every single order and cannot
give itself a bigger one.

The **kill switch** is a file. If the file exists, nothing trades. That is the
whole design. It is deliberately the dumbest mechanism in the system, because
the moment you need it is the moment everything cleverer has already broken —
no API to call, no dashboard to load, no credentials to find. Someone types
`touch HALT_TRADING` and it stops.

The **gate** is the thing that says no. Every proposed order goes through it,
and it checks the mandate, the account-wide risk limits, the current book, and
the kill switch. The important word is *fail-closed*: if anything goes wrong —
the mandate file is missing, the position service is down, a number is garbage,
the code itself throws — the answer is no. A gate that says "I couldn't check,
so I'll allow it" is worse than no gate, because it is trusted.

The **audit ledger** is the record. Every decision, allow or deny, with the
reason, in an append-only file that makes after-the-fact edits detectable.

## What this package cannot do

No sockets, no HTTP client, no exchange library, no subprocess, no credentials,
no live flag. The gate's output is an inert `Decision` object; acting on one is
the job of an execution shell that does not exist yet.
`tests/village/test_no_execution_capability.py` enforces this by scanning every
module for network, subprocess, order-transmission and destructive-filesystem
calls — and proves each scan can fail by planting a violation in a throwaway
copy of the source, the same shape of guard `tests/mission_control/` uses for
the read-only UI layer.

## Wiring it up

```python
from village import AuditLedger, KillSwitch, PreTradeGate, ProposedOrder

gate = PreTradeGate(
    mandate_path="config/mandates/victor-001.yaml",
    risk_limits_path="risk.yaml",
    kill_switch=KillSwitch("HALT_TRADING"),
    ledger=AuditLedger("data/audit/gate.jsonl"),
    positions=my_position_source,
)

decision = gate.evaluate(ProposedOrder(...))
if decision.allowed:
    ...  # the execution shell's problem, not this package's
```

`evaluate()` never raises. There is nothing for a caller to catch and
misinterpret as "no objection".

## Two things a reviewer should check first

**An ALLOW is derived, not assigned.** `Decision.allowed` is true only when the
set of checks that actually ran equals `REQUIRED_CHECKS` *and* none of them
objected. So every early return in the gate denies by construction, and a check
that silently stops running turns decisions into denials rather than into free
passes. There is no `allowed = True` anywhere to get stranded by a refactor.

**Config is re-read on every call.** The mandate and the risk limits are loaded
per order, not at startup. A mandate deleted, truncated or corrupted at 10:00
stops trading on the next order rather than at the next restart. This is why
`load_mandate` is cheap and why the loader has a file-size cap.

## `risk.yaml` does not exist yet

SPEC §12 puts the account-wide risk configuration under the live risk layer,
outside this package's charter. `village` only ever *reads* it, by a path passed
in. Until that file exists, the gate denies every order with
`risk_config_missing` — which is the correct behaviour, not a gap. See
`village/examples/risk.example.yaml` for the shape, and
`village/examples/mandate.example.yaml` for a mandate.

## Limits, layered

Where the mandate and the risk file speak to the same quantity, **the tighter
one binds**. Neither file can be edited to widen the other.

| Quantity | Mandate (per pod) | Risk file (account) |
|---|---|---|
| Symbol universe | `instruments` | — |
| Single order, units | `max_order_size` | — |
| Single order, notional | `max_order_notional` | `max_order_notional` |
| Position per name, units | `max_position` | — |
| Position per name, notional | — | `max_position_notional` |
| Gross exposure | `max_gross_notional` | `max_gross_notional` |
| Net exposure | `max_net_notional` | `max_net_notional` |
| Daily loss | `max_daily_loss` | `max_daily_loss` |
| Snapshot staleness | — | `max_snapshot_age_seconds` |

Exposure checks are **post-trade**: the order is assumed to fill completely,
because it could.

## Tests

```
tests/village/test_mandate.py                  malformed mandates must reject, never default
tests/village/test_killswitch.py               presence halts; doubt halts
tests/village/test_ledger.py                   append-only, proven four ways
tests/village/test_gate.py                     the one allow, and each limit denying
tests/village/test_gate_adversarial.py         everything broken, one thing at a time
tests/village/test_no_execution_capability.py  this package cannot reach an exchange
```
