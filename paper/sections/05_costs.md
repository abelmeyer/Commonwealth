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

That was the ratchet working exactly as designed, and it was the end of the story for
less than a day. The next two subsections are what happened when the instrument behind
those measurements was itself put on trial — the adoption and its partial rescission
carry the same date, 2026-08-09.

## 5.4 The instrument on trial: validating the fill simulator against real venue orders

A cost model can be conservative in every parameter and still be optimistic overall if
the machinery that turns a book into a fill is wrong. So the fill simulator was
validated against orders the venue had already executed (`tests/fillsim_validation/`;
Track AY, D-114). Every recorded print is a ready-made counterfactual: some taker sent
a marketable order and the venue reported what it got, so the experiment replays an
order the market actually ran instead of inventing a hypothetical one.

The method, and the three places it refuses to make itself look good:

1. Recorded prints are grouped into **sweeps** on `(event_ts, side)`. A venue prints one
   row per maker order consumed, so one marketable order that eats three resting orders
   prints three rows; scoring those rows separately would compare the second and third
   against a fresh top of book and **manufacture optimism out of bookkeeping**.
2. The book is reconstructed at `known_ts − 1 ns` through the project's own
   reconstruction — the same code an Arena backtest uses — so an update stamped in the
   very nanosecond of the print, which can be the venue reporting the consumption being
   predicted, is invisible.
3. Simulated and realised VWAP are compared, normalized by **the realised trade price,
   not the reconstructed mid**: the mid is an output of the reconstruction under test,
   so normalizing by it would let a corrupt book rescale its own error. Positive means
   the simulator did better than reality — the dangerous direction.

The sign convention every conclusion depends on was checked against the data rather
than a docstring: if the recorded `side` were the maker's rather than the aggressor's,
every direction in the report would invert. On the SOL-USD clean sample the median
realised slippage against the mid is +0.69 bps on **both** sides — one half-spread paid
on a ~1.38 bps spread, which is what takers do and the exact opposite of what makers do.

The findings:

* **Fed the pipeline exactly as a backtest would feed it, the simulator filled BTC-USD
  orders at better prices than the venue actually gave on 77.4% of orders, by a median
  of +4.708 bps, and ETH-USD on 87.9% of orders by +4.365 bps.** Against the spread the
  cost model was charging those symbols at the time — 0.0154 and 0.0523 bps — that is
  **305× and 83× the entire modelled spread**: not a disagreement inside a conservative
  envelope, but larger than the envelope.
* **The fill model itself is not the defect.** On SOL-USD, where the reconstructed book
  is coherent (248 of 252 sweeps clean, 98.4%), `simulate_taker_fill` reproduces the
  realised VWAP of **248 genuine Kraken orders to floating-point noise** — median
  optimism 0.0000 bps, maximum 2×10⁻¹² bps, and not one order simulated better than it
  traded. The arithmetic is right; the book it is handed is wrong.
* **The cause is the recording.** Every snapshot in the fixture carries exactly three
  bids and three asks — the recorder ran at `book_max_depth=3` — and the stream carries
  no size-zero removals for prices leaving that window. A correct last-write-wins
  reconstruction therefore accumulates every price ever quoted and returns stale
  extremes as the touch: the BTC-USD book goes from three levels a side and a sane
  +0.0155 bps spread at the snapshot to **over 1,500 levels a side and a −40 bps spread
  twenty-five minutes later**, and does not recover until the next snapshot. SOL-USD
  escapes because its tick is coarse relative to its movement over the window, so the
  top-three window sits on the same few prices — same code, same reconstruction,
  coherent book, which is what rules out the reconstruction code as the cause.
* **Two of three symbols are therefore reported NOT VALIDATABLE rather than given a
  number.** Only 80 of 677 BTC-USD orders (11.8%) and 6 of 330 ETH-USD orders (1.8%)
  can be scored against a book that could actually have existed, and those survivors
  are not a random sample — they are the moments just after a snapshot, before the
  reconstruction degrades. Reporting a reassuring median over them would be exactly the
  averaging-away the track was chartered to refuse; the as-shipped figures above are
  reported because they are what a backtest would consume, not because they measure the
  model.
* **No size bias, in either direction.** All 1,259 scored orders filled in full from
  displayed depth: the simulator never claimed liquidity that was not shown and never
  fell short of what the venue supplied.

What the validation does **not** cover is stated inside it rather than left to be
inferred. The maker / queue-position model is not validatable from this fixture at all,
in any amount: validating a passive fill requires a record of one of *our* passive
orders — where it joined, whether it was reached, when it was cancelled — and the
fixture contains only anonymous public prints, so no proxy would be honest and none was
invented. SOL-USD's VALIDATED verdict covers small marketable orders against the touch
— median order **$60**, 95th percentile **$4,391**, deepest walk in the whole clean
sample three price levels, and only 10 of 248 orders walking past a single price at all
— and explicitly not the multi-level walk at institutional size, the regime where a
taker cost model earns its keep. Time-of-day and regime variation are untouched, the
usable window being ~54 minutes per symbol across three bursts in 4 of 24 UTC hours.
Nothing extends beyond Kraken spot and these three symbols.

Finally, the validator has been shown able to fail: a self-test plants known biases in a
stand-in simulator and asserts the harness reports them with the right sign and
magnitude, because a validator nobody has seen fail is not evidence
(`tests/fillsim_validation/test_harness_selftest.py`).

## 5.5 Amendment 5: the adoption is rescinded where the instrument was broken

The finding reached past its own charter, and the track reported that too. The spread
calibrator kept a sampled book state only when the spread came back non-negative — it
**dropped crossed states silently and reported no count**. On the corrupted
reconstruction that discarded 95% of BTC-USD samples (**9 of 200 survive**) and 98.5%
of ETH-USD (**3 of 200**), and the survivors are precisely the values Amendment 4 had
promoted into the shipped cost model: BTC-USD's 0.0154 bps against its 2.0 bps
pre-registered guess, a **~130× reduction in modelled spread cost resting on nine
non-random samples**. SOL-USD is unaffected — 192 of 200 survive, and its is the
reconstruction the fill validation scored coherent.

Amendment 4's justification had been metrological: *the measurements come from our own
recording*. For these two symbols that justification fails at its root, because the
instrument was broken and nine unrepresentative samples are not a measurement. The
error's direction is the one RULES §3's ratchet exists to prevent — cheaper than
reality, flattering every backtest that would have consumed it.

So **RULES Amendment 5 (2026-08-09)** rescinds Amendment 4's *application* for exactly
those two symbols: `spread_bps_median`/`spread_bps_std` revert to the pre-registered
guesses on BTC-USD (2.0 / 1.5 bps) and ETH-USD (3.0 / 2.0 bps), SOL-USD keeps its
measured pair, and every `sigma_daily` adoption stands, σ being measured from the trades
stream the book defect does not touch (D-114, D-117). Three details of *how* it was
done carry more of the methodological weight than the numbers:

* **The revert raises modelled cost, which §3 permits at any time with no amendment at
  all.** It was written as a dated amendment anyway, because it rescinds part of a prior
  amendment's application and this paper has to be able to cite the chain end to end.
* **The rescission is a new layer in the calibration pipeline, running strictly after
  the Amendment 4 promotion — not an edit to it.** The decision trail the code executes
  reads *withheld → promoted → rescinded*, which is what actually happened, rather than
  history being tidied into a state that was never true (D-117).
* **The silent drop was made loud in the same change.** The calibrator now counts and
  logs crossed and one-sided drops on every run and warns when fewer than half the
  sampled states survive; Amendment 5 declares any such calibration non-adoptable
  regardless of direction. Re-adoption for BTC-USD and ETH-USD additionally requires a
  recalibration measured *after* the recorder is fixed **and** scored VALIDATED by this
  same harness — a precondition that did not exist before the harness did.

The residual is not zero, and §8.2 states it rather than this section: the restored
guesses do not cover the measured optimism.

## 5.6 Case study in honest measurement: D-094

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
numbers in §5.3–§5.5 knowing what "measured" means in this repository — including the
part where a measurement was accepted, audited, and then taken back.

## 5.7 What is still a guess, on the record

At the time of writing: the impact coefficient Y (awaiting live fills, per RULES §3);
the maker adverse-selection default (awaiting real markouts — and per §5.4 not
validatable at all from any fixture this project currently holds); the time-of-day
spread profile (honestly not estimable from the fixture's 4 covered hours of 24); and
now the **BTC-USD and ETH-USD spread pair**, which is back to its pre-registered guess
and is known to be a guess rather than a measurement (Amendment 5).

One item has left this list and moved to §8. The fill simulator's validation against
held-out recorded trades was the open Phase 2 acceptance, chartered with the explicit
instruction that a measured *optimistic* bias outranks a green test suite in its report
(PROGRESS Phase 2). It found one, and the instruction held. What is still open is not
the validation but the defect it found — the recorder's book depth — and §8.2 states
what that costs any verdict produced before the fix lands. None of these is hidden in a
default.
