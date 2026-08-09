---
title: Execution — the adapter boundary and the paper adapter
date: 2026-08-09
status: build-only
related: [SPEC-12, SPEC-6, D-030, D-005, D-095]
---

# `execution/` — orders in, simulated fills out (SPEC §12, §6)

`village/` is the half of the Victors' Village that says **no**. This is the
half that acts on a **yes** — and the only thing in it is a PAPER adapter that
acts on it against a recorded or synthetic order book.

| Module | Job |
|---|---|
| `execution/protocol.py` | The `ExecutionAdapter` contract, and what it deliberately omits |
| `execution/messages.py` | `ExecutionOrder`, `Fill`, `OrderAck`, `CancelAck` — inert records |
| `execution/books.py` | Liquidity: recorded L2 or a synthetic ladder, one shared walk |
| `execution/positions.py` | The position book — Arena's accounting, readable by the gate |
| `execution/paper.py` | `PaperExecutionAdapter`: gate-first, audited, simulated |

## In plain English

An **execution adapter** is the piece that turns "we have decided to buy one
bitcoin" into "we bought one bitcoin at this price". A real one talks to an
exchange. This one talks to a recording of an exchange: it looks at what was
actually on offer at the moment the decision was made, takes as much of it as
the order asks for, and tells you what that would have cost.

Before any of that happens, the order goes to the **pre-trade gate** in
`village/` — the thing that checks it against the mandate, the account risk
limits and the kill switch. If the gate says no, the order stops there. It is
not retried, not re-judged, and the market is not even consulted.

A **paper** adapter matters because it is where a strategy's assumptions meet
an order book that does not care about them. A backtest can be optimistic in a
hundred quiet ways; running the same orders through the same gate and the same
book walk that live trading will use is how those get found before money does.

## The live adapter is not here

It needs explicit operator approval that does not exist (CLAUDE.md hard safety
invariants). And this package is not a half-built live path waiting for a
switch: there is no credential field, no connection method, no environment
lookup, and no live flag. A live adapter will have to **add** those under
review rather than fill in blanks left for it.

`tests/execution/test_no_execution_capability.py` enforces that three ways,
each with a planted-violation test proving the guard can fail:

1. source scans over every module for network, subprocess, order-transmission,
   credential and live-flag calls (run over code with docstrings and comments
   stripped, so the prose describing the guard does not trip it);
2. a structural scan of every class in the package for a field, constructor
   parameter, slot or attribute whose name reads as a credential — the
   charter's *structurally unable to hold an API key*;
3. a runtime check that `PaperExecutionAdapter` declares `__slots__`, so
   `adapter.api_key = ...` raises `AttributeError` and the object cannot grow
   one either.

## What a reviewer should attack first

**"The gate runs first, and a denial is final."** That is the claim the whole
package rests on. It is pinned in `tests/execution/test_gate_first.py`, and
"first" is proven with a book source that records every consultation, so the
assertion is that a denied order was never **walked** — not merely that no fill
survived, which an adapter that simulated and discarded one would also pass.

Finality is three separate properties, one test each: a denied order is never
walked; no position, P&L, fill or fee state moves; and the order id is burned
at judgement time so a retry is a `duplicate_order_id` rejection rather than a
second bite at the gate. That last one closes the loop where a caller retries
on denial until the limits happen to move.

**The honest boundary, stated rather than buried:** mid prices *are* read
before the gate. They have to be — the gate's gross/net/notional checks cannot
be computed against a book with no valuation. Marking is read-only and carries
no order semantics; working the order is what waits for the gate.

## Design decisions worth knowing

**Immediate-or-cancel only.** A resting order has a queue position, and a queue
position is an assumption — `arena.fills` needs an optimistic *and* a
conservative model to bound it honestly. An adapter that quietly rested orders
would be reporting a queue position it never earned. Anything else is rejected
with `unsupported_time_in_force`.

**The limit price is a hard cap, and that is gate integrity, not preference.**
The gate values an order's notional at its limit price. If a fill could land
above it, the executed notional would exceed the one the gate approved, and the
account limit would have been checked against a number that never happened. So
every order here is a marketable limit order, and a fill whose VWAP breaches
its own cap is rejected as a malformed simulation *even when the book source
produced it* — a collaborator's arithmetic is not the safety boundary.

**Audit before commit.** The fill and the outcome are written to the append-only
hash-chained ledger *before* the position book moves. A ledger failure makes the
order an `audit_unavailable` rejection with nothing changed: an unauditable fill
is not a fill (SPEC §12, D-030 primitive 4).

**One walk, two sources.** Recorded and synthetic books both end in
`costs.taker.simulate_taker_fill`. The synthetic helper builds a
`BOOK_SCHEMA`-valid *frame*; it is data, not a second simulator. There is
deliberately no `SyntheticBookSource` class, because a second class is a second
place for the two paths to diverge — and a synthetic test that exercised softer
code would be testing nothing.

**Position accounting is `arena.portfolio`, not a copy of it.** Research and
live are only comparable if a fill means the same thing to both (D-005). A
second implementation here would be a place for paper P&L and backtest P&L to
disagree silently, which is the gap the attribution table exists to close.

**`submit` never raises.** Same reasoning as `village.gate.evaluate`: there must
be nothing for a `try/except` caller to catch and read as "no objection". A bug
in this package is a recorded rejection.

## Known omissions — stated here, not discovered later

* **Fees are zero unless a fee model is passed.** `Fill.fees_modelled` carries
  the flag on the data, because a zero-fee fill is a flattering fill and the
  reader of an attribution row needs to see that. `costs.fees` is the natural
  thing to pass. A fee model that returns a rebate is refused: a negative cost
  needs a dated RULES §3 amendment, not a code path.
* **No market impact.** The walk consumes the book as recorded and does not
  model the book's reaction to our own order; `costs.impact` prices that
  separately (SPEC §6).
* **No latency.** The order is judged and worked at `decision_ts`. A real venue
  would see it later, and later is worse — so these fills are optimistic by
  exactly one round trip until `arena.latency` is wired in here.
* **One `Fill` per order**, aggregating the levels the walk consumed
  (`levels_walked`, `worst_price` keep the provenance). A real venue reports the
  pieces; the aggregate has the same economics and none of the false precision.
* **Nothing here has run against real recorded data yet.** The book source
  accepts a real `BOOK_SCHEMA` frame from the VPS store by construction, but
  every test in this package uses the synthetic builder.
* **The day boundary is the operator's.** `PositionBook.start_new_day()` resets
  the counters the daily-loss limit reads; this package does not own a calendar
  and guessing one would reset a loss limit at the wrong moment.

## Wiring it up

```python
from datetime import datetime, timezone

from execution import (
    ExecutionOrder,
    PaperExecutionAdapter,
    PositionBook,
    synthetic_book_source,
)
from village import AuditLedger, KillSwitch, PreTradeGate

positions = PositionBook("victor-001")
ledger = AuditLedger("data/audit/execution.jsonl")

gate = PreTradeGate(
    mandate_path="config/mandates/victor-001.yaml",
    risk_limits_path="risk.yaml",
    kill_switch=KillSwitch("HALT_TRADING"),
    ledger=ledger,
    positions=positions,          # the gate reads the adapter's own book
)

book = synthetic_book_source(
    {"BTC-USD-PERP": {"bids": [(49_990.0, 1.0)], "asks": [(50_010.0, 1.0)]}},
    known_ts=datetime(2026, 8, 9, 11, 59, 59, tzinfo=timezone.utc),
)

adapter = PaperExecutionAdapter(gate, book, positions, ledger)

ack = adapter.submit(
    ExecutionOrder(
        order_id="ord-1",
        pod_id="victor-001",
        instrument="BTC-USD-PERP",
        side="buy",
        quantity=1.0,
        limit_price=50_050.0,      # the cap, and the gate's notional valuation
        decision_ts=datetime(2026, 8, 9, 12, 0, tzinfo=timezone.utc),
    )
)

if ack.rejected:
    print(ack.reject_code, ack.gate_codes, ack.reason)
```

`risk.yaml` does not exist yet (SPEC §12 puts it under the live risk layer,
outside `village`'s charter). Until it does, the gate denies every order with
`risk_config_missing` and this adapter rejects every order with `gate_denied` —
which is correct behaviour, not a gap. `village/examples/risk.example.yaml` and
`village/examples/mandate.example.yaml` show the shapes.

## Tests

```
tests/execution/test_books.py                    one walk; the known_ts cutoff bites; caps trim
tests/execution/test_positions.py                Arena's accounting, and every refusal
tests/execution/test_paper_adapter.py            the permitted path and its edges
tests/execution/test_gate_first.py               the central claim — attack this one
tests/execution/test_adversarial.py              lying books, broken ledgers, rubbish callers
tests/execution/test_no_execution_capability.py  this package cannot reach a venue or hold a key
```
