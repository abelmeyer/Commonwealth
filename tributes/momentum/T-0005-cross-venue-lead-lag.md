---
id: T-0005
name: cross_venue_lead_lag
district: D1
family: momentum
author: human
status: draft
created: 2026-08-09
mechanism: >
  RULES §4 H4, verbatim — mechanism: "Deepest venue impounds information
  first." Predicted sign: "Thin venues follow; likely NOT tradeable after
  fees (null expected — publish it)." Expansion (elaboration only, not
  improvement): informed flow routes to the deepest book because that is
  where size executes cheapest, so the deep venue's price moves first and
  the thin venue's follows within seconds as arbitrageurs and quoters
  update. Whoever quotes stale prices on the thin venue pays; they keep
  paying only to the extent latency and fee frictions stop faster players
  from closing the gap — which is why the registered expectation is a null
  after Arena costs, and the null is the publishable result.
predicted_sign: positive
horizon: 1m
universe: kraken_plus_second_venue_pending_signal_tap
entry_rules: >
  Track the latest trade price for the symbol on the leader and follower
  venues separately. When both are known and gap = (leader - follower) /
  follower exceeds gap_threshold (0.1%) in magnitude, BUY the follower if
  the leader is above, SELL if below; silent inside the band. Re-signal
  only on view flip. Implementation:
  tributes/momentum/cross_venue_lead_lag.py (computes on EventContext trade
  events only, keying its own per-venue state).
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

# T-0005 — Cross-venue lead-lag (H4)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot.

## Data availability (why this cannot run on real data yet)

We record exactly one venue (Kraken, D-036). H4's registration anticipated
the optional Binance VPS *signal tap* as the second-venue source; until the
operator stands that up, no real two-venue stream exists, and this
strategy runs on synthetic two-venue frames only
(`tests/tributes/test_cross_venue_lead_lag.py`).

## Structural notes (flagged for the integrator)

- `predicted_sign: positive` records the direction of the registered
  prediction (follower moves toward leader); the registration's own
  expectation is that the effect does NOT survive fees — the null is the
  publishable outcome, per the verbatim text above.
- `arena.orders.Order` has no venue field, so "trade on the thin venue" is
  expressible only as which venue's book the event stream carries; venue
  routing belongs to the execution adapter (Track AU).
