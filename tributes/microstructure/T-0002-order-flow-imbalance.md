---
id: T-0002
name: order_flow_imbalance_cks
district: D1
family: microstructure
author: human
status: draft
created: 2026-08-09
mechanism: >
  RULES §4 H2, verbatim — mechanism: "Mechanical price impact of net
  aggressive flow." Predicted sign: "OFI positively predicts short-horizon
  returns." Expansion (elaboration only, not improvement): takers who cross
  the spread consume displayed liquidity; when that consumption is
  persistently one-sided, price must move through the book mechanically —
  no information content is required, only the arithmetic of depth
  (Cont–Kukanov–Stoikov). The payers are urgent takers who demand immediacy
  faster than makers replenish; they keep paying because urgency is a
  recurring need (hedging, liquidation, momentum entries), so trading in
  the direction of net aggressive flow captures the tail of impact that has
  not yet printed.
predicted_sign: positive
horizon: 5m
universe: kraken_spot_btc_eth_sol
entry_rules: >
  Over the trailing window (20) trade prints for the asset, compute OFI =
  sum of signed taker sizes / gross volume, in [-1, +1]. BUY when OFI >
  threshold (0.6), SELL when OFI < -threshold; silent inside the band and
  until the window is full. Re-signal only on view flip. Implementation:
  tributes/microstructure/order_flow_imbalance.py (computes on EventContext
  trade events only).
exit_rules: >
  Exposure flips with the signal (reference-strategy convention): an
  opposite-side signal closes the standing exposure. No stop beyond the
  pre-committed kill criteria below.
sizing: fixed_units_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0002 — Order-flow imbalance, Cont–Kukanov–Stoikov (H2)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot.

## Implementation notes (flagged for the integrator)

- **OFI form.** The registered mechanism names *net aggressive flow*, so
  OFI is computed from signed taker trade prints. CKS's original OFI uses
  best-quote (L1) deltas; swapping that in would refine the registered
  hypothesis, which the slate forbids ("as registered, never improved").
  If the quote-delta form is wanted, that is a registration-time decision.
- **Family.** The Round 10 charter's AS/AT family split (momentum+reversal
  / carry+vol) left H2 unassigned; `microstructure` is the honest SPEC §7
  label and matters because DSR's N pools trials by family+district.
- This is the PROGRESS.md Phase 3 reservation "T-0002 order-flow imbalance
  (D1)".
