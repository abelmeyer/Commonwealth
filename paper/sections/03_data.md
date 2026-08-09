---
paper_section: 3
title: Data
status: written-now
---

# 3 · Data: point-in-time by construction, leak-tested by CI

## 3.1 The two-timestamp rule

Every record in the data layer carries two timestamps: `event_ts` (when the event
happened at the source) and `known_ts` (when we could first have known it). **All
features compute on `known_ts`, never `event_ts`** (SPEC §5). The rule is enforced at
the storage boundary by schema contracts on every table and at read time by the PIT
loader, which raises on `known_ts < event_ts` by default (`cornucopia/loaders/`,
D-067). The two honest edge cases are worth stating because they went opposite ways,
deliberately:

* A **polled snapshot** (Kalshi order books) legitimately imputes `event_ts = known_ts`,
  because the poll cadence *is* the book's clock, and the imputation is flagged in the
  row (D-038). Trades keep the venue's own timestamp as `event_ts`, so polling latency
  appears honestly in `known_ts`.
* An **undated SEC filing fact is dropped, not imputed** — there is no honest way to
  guess when a filing became public, so a fact without a filing date is unusable
  (D-055). EDGAR fundamentals are keyed to *filing* dates, never fiscal period ends,
  which makes them point-in-time by construction; the loader was verified to give a Q1
  fact filed five weeks after quarter-end its full 31 days of honest lag.

The only sanctioned `event_ts` read in the codebase is funding *accrual* — a realized
cash flow charged on the venue's clock whether or not our feed had delivered the
message. That is accounting of an outcome, like a fill, not a decision feature; no
decision may condition on a funding rate before its `known_ts` (D-068).

## 3.2 Record what you can trade

D1 market data is recorded from Kraken spot (BTC/ETH/SOL-USD, L2 book + trades),
continuously, from our own recorder — because historical L2 is expensive to buy and
free to record, and every unrecorded day is unrecoverable (D-011). The venue choice
itself is a methodological decision: an earlier plan to record the deepest offshore
perp venues via VPS was rejected when the operator asked whether those venues could
ever be *traded* — they cannot (US-person KYC exclusions), so their data could never be
validated against our own fills on the same venue. Building the research foundation on
a venue whose fees, queue dynamics, and fills we can never experience is exactly the
class of self-deception the platform exists to catch, so the recording venue and the
trading venue are the same by rule: **record what you can trade** (D-035, D-036).
Funding/open-interest channels — and the hypotheses that need them (H1; H10's perp
framing) — stay registered but deferred until a US-legal derivatives connector exists
(SPEC §5 v1.4).

## 3.3 The lookahead audit suite is a required merge check

Four audits run in CI, and a data-layer change structurally cannot merge with them red
(D-018; branch protection with no admin bypass):

1. **Future-NaN** — erase everything with `known_ts > t`; features at t must be
   byte-identical (`tests/lookahead/test_future_nan.py`).
2. **Shuffle** — a strategy run on label-shuffled data must produce ~0 information
   coefficient; catches leakage anywhere in the pipeline
   (`tests/lookahead/test_shuffle.py`, `test_shuffle_arena.py`).
3. **Universe** — the point-in-time universe at a historical date must contain
   since-delisted names (`tests/lookahead/test_universe_delisted.py`).
4. **Schema contracts** — pandera on every table (`tests/lookahead/test_schema_contracts.py`).

A leak detector validated only against leaks its own author planted is circular — it may
discriminate on the author's imagination rather than on leakage. So the suite was
falsified independently at review: audit #1 was re-implemented from first principles and
run against three leak shapes its author never wrote (a centered window, a full-sample
mean, a `shift(-1)` next-price). All three were caught; the honest feature stayed
byte-identical (D-067). The shuffle audit's **detection floor was then measured** rather
than assumed: holding order cadence constant and varying only directional accuracy, a
leak conferring a ~70% hit rate is caught and one conferring ~60% is not (D-086). That
floor, what was done about it, and what it still cannot do are §4.3 and §8.1.

## 3.4 The tape's own provenance is auditable

The recorded tape is the irreplaceable asset, so its damage history is public record
rather than smoothed over: every recorder incident — dropped write batches (D-047), the
disk-full crash loop (D-078), manual restarts and a real 15-minute gap (D-076, D-077),
the storage-bloat discovery and store rebuild (D-094, D-096) — has a dated entry, and
the nightly QC audit reports gaps with a classification (leading/interior/trailing) that
counts a gap *against* the tape unless the feed verifiably did not exist yet; an audit
that excuses what it cannot verify is not fail-closed (D-103, D-042). Real recorded data
enters the research code as committed fixtures only after a check that no byte of it
could be any tribute's holdout — mechanical here, since no tribute yet existed, and
re-run against crystallized registration dates for any future export (D-096; RULES §1).
