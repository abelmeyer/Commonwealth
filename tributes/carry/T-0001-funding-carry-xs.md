---
id: T-0001
name: funding_carry_xs
district: D1
family: carry
author: human
status: draft
created: 2026-08-09
mechanism: >
  RULES §4 H1, verbatim — mechanism: "Leveraged retail longs pay financing;
  we are the counterparty." Predicted sign: "Short crowded-funding side
  earns carry." Expansion (elaboration only, not improvement): perpetual
  futures keep price near spot via a funding payment between longs and
  shorts. When retail leverage crowds the long side, funding turns positive
  and the crowded longs pay whoever holds the short side — us. They keep
  paying because the demand for leveraged long exposure is structural
  (conviction, lottery preference, momentum chasing), not a mispricing that
  closes when noticed. Cross-sectionally, shorting the highest-funding
  symbol and longing the lowest collects that differential while staying
  roughly market-neutral.
predicted_sign: positive
horizon: 8h
universe: d1_perps_pending_kraken_derivatives_connector
entry_rules: >
  On each funding observation, rank the universe by latest known funding
  rate. If rates are known for >= min_universe (2) symbols and the
  max-minus-min dispersion >= min_dispersion (1e-4 per funding interval),
  SELL the highest-funding symbol and BUY the lowest-funding symbol.
  Re-signal only when the (short, long) pair changes; unwind the old pair
  first. Implementation: tributes/carry/funding_carry.py (computes on
  EventContext funding events only).
exit_rules: >
  Positions roll with the ranking: a pair change unwinds the old pair with
  opposite orders. No stop beyond the pre-committed kill criteria below;
  the position is flat whenever dispersion stays below min_dispersion and
  no pair was previously established.
sizing: fixed_units_per_leg_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0001 — Cross-sectional funding carry (H1)

**DRAFT — not registered.** This manifest has not passed intake, spends no
trial, and `trials_at_entry: 0` is a placeholder: the real MLflow counter
snapshot is taken by `intake.registrar` at registration, which is
operator-gated and has NOT happened.

## Data availability (why this cannot run on real data yet)

We record Kraken spot only (D-036): `l2_book` + `trades`, no funding
channel — spot has no funding. H1's execution was explicitly deferred at
venue ratification to the Kraken Derivatives US connector (~Phase 4). The
strategy is exercised against synthetic funding frames only
(`tests/tributes/test_funding_carry.py`).

## Registration notes

- Kill criteria were not part of the RULES §4 table (the slate registered
  mechanism + predicted sign; "full manifests to be written at Phase 3").
  The values above are the SPEC §7 template defaults, consistent with the
  RULES §6 drawdown ladder (−8% → benched); they are pre-committed here at
  draft time and must be ratified at registration.
- The two-leg equal-unit sizing is a draft placeholder; real sizing goes
  through the allocator with a vol target at registration.
