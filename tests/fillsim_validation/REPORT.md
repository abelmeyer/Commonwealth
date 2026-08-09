---
track: AY
phase: 2
subject: costs.taker.simulate_taker_fill (via costs.book.book_state)
fixture: fixtures/real/ (D-096)
measured: 2026-08-09
verdict_btc: NOT VALIDATABLE
verdict_eth: NOT VALIDATABLE
verdict_sol: VALIDATED
headline: as-shipped pipeline is optimistic by +4.7 bps (BTC-USD) / +4.4 bps (ETH-USD) median
---

# Fill-simulator validation against held-out recorded trades

Reproduce with `python -m tests.fillsim_validation.harness` (needs `pyarrow`).

## The finding, first

**Fed the committed real-data fixture through the project's own book
reconstruction — exactly what an Arena backtest does — the taker fill
simulator fills BTC-USD and ETH-USD orders at prices better than the venue
actually gave, on 77% and 88% of orders respectively, by a median of +4.7 and
+4.4 basis points.** That is the dangerous direction: a simulator that fills
too generously flatters every backtest that uses it.

For scale, the spread term the cost model charges for these symbols is
0.0154 bps (BTC-USD) and 0.0523 bps (ETH-USD). The measured optimism is
**305× and 83×** the entire modelled spread — not a disagreement inside a
conservative envelope, but larger than the envelope.

**The fill model itself is not the defect.** On SOL-USD, where the
reconstructed book is coherent, `simulate_taker_fill` reproduces the realised
VWAP of 248 genuine Kraken orders to floating-point noise: median optimism
0.0000 bps, maximum 2e-12 bps, and not one order simulated better than it
traded. The arithmetic is right. What is wrong is the book it is handed.

## Method

Each recorded trade is a ready-made counterfactual: some taker sent a
marketable order and the venue reported what it got. So the experiment does
not invent a hypothetical order — it replays the one the market already ran.

1. Group recorded prints into **sweeps** on `(event_ts, side)`. A venue prints
   one row per maker order consumed, so one marketable order that eats three
   resting orders prints three rows; scoring rows separately would compare the
   2nd and 3rd against a fresh top of book and manufacture optimism out of
   bookkeeping. On this fixture `known_ts` is identical within every such
   group (max spread 0.0000 s), so the grouping never merges messages that
   arrived at different times.
2. Reconstruct the book at `known_ts - 1ns` via `costs.book.book_state` —
   strictly prior information, so a book update stamped in the same nanosecond
   as the print (which can be the venue reporting the very consumption we are
   predicting) is invisible.
3. Ask `costs.taker.simulate_taker_fill` for the same side and the same size.
4. Compare VWAP and filled size against what the venue delivered.

`optimism_bps = side_sign * (actual_vwap - sim_vwap) / actual_vwap * 1e4`,
**positive = the simulator did better than reality**. The denominator is the
realised trade price, not the reconstructed mid: the mid is an output of the
same reconstruction under test, so normalising by it would let a corrupt book
rescale the error being measured.

Sweeps are excluded only when there is no book to compare against — the
freshest book update is more than 120 s stale, or a recorder outage separates
them. Reconstructions that come back one-sided or **crossed are kept and
flagged, never dropped**.

**The assumption every sign rests on**, checked against the data rather than a
docstring: the recorded `side` is the *aggressor's*. If it were the maker's,
every direction in this report would invert and "optimistic" would name the
safe outcome. On the SOL-USD clean sample the median realised slippage against
the mid is **+0.69 bps on both sides** — one half-spread paid on a ~1.38 bps
spread, which is what takers do and the exact opposite of what makers do. A
flipped convention would read −0.69.

## Results

| symbol | verdict | sweeps | clean | clean % | trade inside touch % | AS-SHIPPED median optimism (bps) | mean | % optimistic | CLEAN median | CLEAN max | CLEAN % optimistic |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BTC-USD | **NOT VALIDATABLE** | 677 | 80 | 11.8% | 11.4% | **+4.708** | +7.240 | 77.4% | +0.0000 | +0.4351 | 2.5% |
| ETH-USD | **NOT VALIDATABLE** | 330 | 6 | 1.8% | 0.9% | **+4.365** | +10.253 | 87.9% | +0.0523 | +0.7690 | 50.0% |
| SOL-USD | **VALIDATED** | 252 | 248 | 98.4% | 94.4% | +0.000 | +0.005 | 0.8% | **+0.0000** | +0.0000 | 0.0% |

*clean* = the reconstructed book was two-sided **and uncrossed**, i.e. a book
that could actually have existed. *trade inside touch* = the recorded trade
price fell within the reconstruction's own `[best_bid, best_ask]`.

**Size bias: none, in either direction.** Every scored order — all 1,259 —
filled in full from displayed depth. The simulator never claimed liquidity
that was not shown, and never fell short of what the venue supplied.

### Per-symbol verdicts

**BTC-USD — NOT VALIDATABLE.** Only 80 of 677 recorded orders (11.8%) can be
scored against a coherent book, and the venue printed *outside* the
reconstructed touch on 88.6% of orders. The 80 survivors are not a random
sample — they are the moments just after a snapshot, before the reconstruction
degrades — so their near-zero bias is a statement about those moments, not
about the symbol. Reporting a median over them would be exactly the
averaging-away this track was chartered to refuse. The as-shipped +4.708 bps
is reported because it is what a backtest would consume, not because it
measures the model.

**ETH-USD — NOT VALIDATABLE.** Worse: 6 clean orders out of 330 (1.8%), and
99.1% of trades printed outside the reconstructed touch. Six observations
support no distributional claim at all.

**SOL-USD — VALIDATED**, with a scope limit stated below. 248 clean orders out
of 252; the simulator is exact on every one.

### What "VALIDATED" does not mean

SOL-USD is validated for **small marketable orders against the touch**:
median order **$60**, 95th percentile **$4,391**, and the deepest walk in the
entire clean sample reached **3 price levels**; only 10 of 248 orders walked
past a single price at all. The multi-level walk at institutional size — the
regime where a taker cost model earns its keep — is **not exercised by this
fixture** and nothing here should be read as covering it.

Also not covered:

- **The maker / queue-position model** (`costs/maker.py`, `arena.QueueFillModel`,
  `arena.TouchFillModel`) is **NOT VALIDATABLE from this fixture at all**, in
  any amount. Validating a passive fill needs a record of a passive order's
  outcome — where it joined, whether it was reached, when it was cancelled —
  and the fixture contains no order of ours, only anonymous public prints.
  There is no proxy that would be honest, so none was invented.
- **Time-of-day and regime variation.** The usable window is ~54 minutes per
  symbol across three bursts, touching 4 of 24 UTC hours (the same limitation
  that left `tod_spread_mult` NOT ESTIMABLE in D-104).
- **Any venue but Kraken spot**, and any symbol but these three.

## Root cause

The defect is in the recorded book stream, not in `costs/book.py` — which
implements the textbook price-keyed last-write-wins delta reconstruction
correctly, and correctly restarts at the latest visible snapshot.

Every snapshot in `fixtures/real/` carries exactly **3 bids and 3 asks**: the
recorder ran with `book_max_depth=3`. The stream is **missing the size-0
removals** for prices that leave that top-3 window. A correct last-write-wins
reconstruction therefore accumulates every price ever quoted and hands back
the stale extremes as "best" bid and ask. The BTC-USD book goes from 3 levels
a side and a sane +0.0155 bps spread at the snapshot to **>1,500 levels a
side and a −40 bps spread** 25 minutes later, and never recovers until the
next snapshot.

The prediction that confirms it: keep only the 3 most recently *updated* live
levels per side and the book becomes coherent again and contains the trades
that really printed — on **every** symbol, including the two where the shipped
reconstruction fails almost completely
(`test_depth_capped_feed_with_missing_removals_explains_it`).

SOL-USD escapes because its tick ($0.01 on a ~$72 asset) is coarse relative to
its movement over the window: the top-3 window sits on the same few prices for
long stretches, so almost no stale levels accumulate. It is the control
group — same code, same reconstruction, coherent book — which is what rules
out `costs/book.py` as the cause.

`recency_capped_touch` is a **diagnostic, not a proposed fix**. Repairing the
reconstruction means editing `costs/` or `cornucopia/`, both outside this
track's charter.

## A consequence outside this track's charter

`costs/calibrate.py:114` keeps a sampled book state only `if sp is not None
and sp >= 0` — it **drops crossed states silently and reports no count**. On
this fixture that discards **95% of BTC-USD samples (9 of 200 survive) and 98%
of ETH-USD samples (3 of 200 survive)**, and those survivors are exactly what
became `DEFAULT_ASSET_PARAMS[...].spread_bps_median` — reproduced to 1e-12 in
`test_shipped_spread_calibration_rests_on_the_surviving_minority`.

Both values were then applied under **RULES Amendment 4** as *less
conservative* than the guesses they replaced: BTC-USD 0.0154 bps against a
2.0 bps guess, a 130× reduction in modelled spread cost, resting on nine
samples. SOL-USD is unaffected (192 of 200 survive).

This track measures and reports it. Whether Amendment 4's application to
BTC-USD and ETH-USD survives the finding is a methodology call for the
integrator and the operator.

## Reproduction

```
pip install pyarrow
python -m pytest tests/fillsim_validation -q -rs
python -m tests.fillsim_validation.harness
```

The real-data tests **skip without `pyarrow`, which includes CI** (D-031
keeps it out of `requirements-dev.txt`). `test_harness_selftest.py` needs no
fixture and always runs: it plants known biases in a stand-in simulator and
asserts this harness reports them with the right sign and magnitude, because
a validator nobody has seen fail is not evidence.
