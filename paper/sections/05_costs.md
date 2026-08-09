---
paper_section: 5
title: "Costs: the model that is not allowed to flatter"
status: written-now
---

# 5 · Costs: the model that is not allowed to flatter

The cost stack is the highest-signal component in the project (SPEC §6), because its
failure mode is the one the project exists to prevent: **a cost model that is quietly
too optimistic makes losing strategies look profitable.** Everything in this section is
built so that optimism has to be visible.

## 5.1 Pre-registered and one-way

RULES §3 fixed the cost assumptions before any strategy existed, with a ratchet: costs
may be made *more* conservative at any time; making them *less* conservative requires a
dated amendment whose justification is independent of any strategy's performance. D1
slippage must come from recorded-L2 fill simulation — never a flat assumption — and the
impact coefficient may be recalibrated **only from our own live fills** (RULES §3).

## 5.2 The stack, and where it refuses to guess in its own favor

Implemented in `costs/` (D-068), reviewed specifically for optimism rather than for
correctness in general:

* **Taker fills** walk the recorded L2 book against displayed liquidity only, with an
  explicit unfilled remainder — never a fill at the last price (`costs/taker.py`).
* **Maker fills** use a FIFO queue-position model — join at the back of the level, fill
  only when traded volume exceeds the queue ahead — with each of its six assumptions
  documented alongside the *direction* in which it errs (`costs/maker.py`).
* **Adverse selection** defaults to the full half-spread, deliberately zeroing the
  maker's spread edge until real markouts replace the guess; post-fill markouts at
  +1s/+10s/+60s are a first-class output (`costs/adverse.py`, D-068).
* **Impact** follows the square-root law with Y = 1.0 — *above* the cited literature
  band (Tóth ≈ 0.5; Zarinelli 0.4–0.8) — and `costs/calibrate.py` **pointedly ships no
  Y-from-data function**, so the live-fills-only recalibration rule cannot be drifted
  around in code (D-068; RULES §3).
* **Fees** are exact per venue and rounded against us where rounding exists (Kalshi:
  100 contracts at 50¢ = $1.75 exactly, fee maximal at 50¢, rounds up) (`costs/fees.py`).
* The composed surface `cost(asset, size, urgency, tod) → (bps_expected, bps_std)` was
  swept over a 42-cell size × urgency grid with the requirement that **no cell may ever
  be negative** — one negative cell is a strategy that profits from friction. The
  minimum observed was +25.24 bps (D-068; `tests/costs/`).

Every parameter not yet grounded in data carries a `GUESS` docstring naming the
measurement that replaces it (D-068). That labeling is load-bearing: it is what made the
next subsection possible.

## 5.3 First contact with real data, and what it bit (D-102)

When the calibrator first ran against our own recorded order books
(`fixtures/real/`, D-096), it bit twice — both times in the honest direction:

* A 50.6-hour recorder outage was being counted as a single one-second return; **88% of
  one symbol's measured variance was that artifact.** Fixed with outage-aware estimators
  that treat a gap as a gap (`costs/calibrate.py`; `tests/calibration/`).
* The measured spreads came out roughly **two orders of magnitude tighter** than the
  pre-registered guesses (e.g. BTC-USD median ≈ 0.015 bps against a guessed 2.0 bps).
  Applying them would *lower* modelled costs — so the worker session that measured them
  **withheld every cost-lowering value** (all six spread parameters, two of three
  volatilities) and applied only the cost-raising ones, declining to author the
  amendment itself (D-102). The time-of-day multiplier was honestly reported NOT
  ESTIMABLE from a fixture covering 4 of 24 UTC hours, and stays at its flat guess
  rather than being invented (RULES Amendment 4, bound 2).

Adoption of the withheld measurements required RULES Amendment 4, and its justification
had to be independent of any strategy's performance. It was, checkably: the trial
counter showed no strategy had ever been evaluated under either parameter set, so there
was nothing the change could rescue — the justification is purely metrological, and
keeping a guess measured to be wrong by two orders of magnitude is not conservatism but
a false model of the world (Amendment 4; D-104). The amendment binds itself to the
measured window; future recalibrations are new amendments or, once live, follow §3's
live-fill clause.

## 5.4 Case study in honest measurement: D-094

The credibility of every measured number above rests on a practice — measure before
acting, publish the correction when a measurement overturns you — and the clearest
demonstration in this project's record is operational rather than statistical. It is
included here because it is the same discipline the cost model runs on.

The recording node's disk filled during Phase 0. The append-only decision log then
records, in order: a recommendation to buy capacity, **withdrawn** when a measured
breakdown showed the arithmetic did not support it (D-079, correcting the session's own
earlier advice); a string-encoding hypothesis, **killed by measurement** (deleting the
suspect columns saved 1.1%; D-090); a fragmentation hypothesis with a measured 65%
recovery claim (D-090); and then the actual cause — the store was **98.5% retained
bookkeeping**: the writer kept every historical version of every append, so 8.9M rows of
market data occupying ~300 MB of payload had grown to 20.91 GB, 2,063.5 bytes per row
against a well-written baseline of ~15 (D-094). The fix was one argument
(`prune_previous_versions=True`); the previous hypothesis's cure, defragmentation, was
tested anyway and made the store 9.4% *larger* — recorded as the correction to D-090,
in a new dated entry, with the wrong number left standing in the log (D-094). The
rebuilt store reproduced every row at 1.0% of the original size, verified by count
(D-096).

Three properties of that episode are the ones this paper wants judged, because they are
the same properties claimed for the cost model: hypotheses were measured rather than
argued; the measurement instrument was built before the conclusion was drawn
(`tools/store_stats.py`, D-080); and being wrong twice in public was cheaper than being
wrong once silently. A reader who accepts that standard can read the calibration
numbers in §5.3 knowing what "measured" means in this repository.

## 5.5 What is still a guess, on the record

At skeleton time: the impact coefficient Y (awaiting live fills, per RULES §3), the
maker adverse-selection default (awaiting real markouts), the time-of-day spread profile
(honestly not estimable from the fixture window), and the fill simulator's validation
against held-out recorded trades — the Phase 2 acceptance still open, chartered with the
explicit instruction that a measured *optimistic* bias outranks a green test suite in
its report (PROGRESS Phase 2). These appear again in §8; none is hidden in a default.
