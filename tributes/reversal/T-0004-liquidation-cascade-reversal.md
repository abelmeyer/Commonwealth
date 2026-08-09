---
id: T-0004
name: liquidation_cascade_reversal
district: D1
family: reversal
author: human
status: draft
created: 2026-08-09
mechanism: >
  RULES §4 H3, verbatim — mechanism: "Forced deleveraging is
  price-insensitive; liquidity providers demand compensation." Predicted
  sign: "Post-cascade short-horizon reversal." Expansion (elaboration only,
  not improvement): a liquidation engine sells (or buys) because margin
  requires it, at any price — the flow carries no view, so the price it
  pushes to is displaced from fair value by exactly the premium demanded by
  whoever absorbs it. The payers are the liquidated: they pay because
  leverage plus adverse moves force them to, recurrently. Standing on the
  other side of the cascade supplies that liquidity and earns the
  displacement back as price mean-reverts over the following minutes.
predicted_sign: positive
horizon: 30m
universe: kraken_spot_btc_eth_sol
entry_rules: >
  Detect a cascade from trade prints: over the last burst_window (10)
  trades vs the baseline_window (50) before them, require burst volume >=
  burst_mult (3.0) x baseline per-trade mean x burst_window, dominant-side
  share >= one_sided_frac (0.8), and price displacement >= displacement
  (0.5%) in the dominant direction. On detection from flat, enter opposite
  the cascade side. Implementation:
  tributes/reversal/liquidation_cascade_reversal.py (computes on
  EventContext trade events only).
exit_rules: >
  Flatten on the first event at or after entry + hold (30 minutes on
  known_ts). Re-entry requires the detection window to refill from empty
  after an exit, so one cascade cannot double-trigger.
sizing: fixed_units_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0004 — Liquidation-cascade reversal (H3)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot.

## Detection proxy (flagged for the integrator)

No liquidation feed is recorded — Kraken spot has no forced liquidations —
so the cascade is identified by its trade signature (one-sided volume
burst + displacement), which is the registered mechanism's own observable:
forced, price-insensitive flow. Real cascade-rich perp data awaits the
Phase 4 Kraken Derivatives US connector; until then the signature detector
is also what the D1 spot data can support.

T-0003 is deliberately NOT used by this tribute: PROGRESS.md reserves it
for H5 residual momentum (D2).
