---
paper_section: 8
title: Limitations
status: written-now
---

# 8 · Limitations

Structural limitations of the platform, written at skeleton time — before results — so
they cannot be tuned to excuse anything specific. Per-tribute limitations land on the
per-tribute pages (appendix) at judgment.

## 8.1 The leak gate has a measured floor

The shuffle audit's detection floor was measured at roughly a 65% directional hit rate:
a leak conferring ~70% accuracy is caught; one conferring ~60% — still an extraordinary
edge in real trading — is not (D-086, after the D-092 retune). A green shuffle audit is
therefore evidence against *gross* leakage, not proof of none; moderate leakage is left
to the statistical gates (DSR, PBO, purged CV) and the Prosecutor. Recorded so no reader
— and no future session of this project — mistakes the gate for more than it is.

## 8.2 Cost realism is bounded by what has been measured — and one bound is currently breached

Volatility and volume parameters are measured from our own recorded trades, and spread
parameters from our own recorded books where that measurement survived audit (RULES
Amendments 4 and 5). The limitations, most serious first:

* **The as-shipped fill pipeline is measurably optimistic on two of three D1 symbols,
  right now.** The fill-simulation validation (§5.4) found it filling BTC-USD orders
  **+4.708 bps** and ETH-USD **+4.365 bps** better than the venue actually did — not
  because the fill arithmetic is wrong (on a coherent book it is exact) but because the
  recorded L2 book stream is depth-capped with no removal events, so the reconstruction
  it consumes degrades between snapshots. RULES Amendment 5 reverted those symbols'
  spread parameters to the pre-registered guesses, which raises modelled cost — **but
  the restored guesses do not cover the measured gap: 2.0 bps of guessed spread against
  +4.7 bps of measured optimism on BTC-USD** (D-117). The honest statement is that
  BTC-USD and ETH-USD backtest costs remain somewhat optimistic until the recorder is
  fixed, and **any verdict produced before that fix must carry this caveat**, on the
  tribute's own page as well as here.
* **The fix is known and scheduled, not done.** It is to record deeper book levels
  and/or the level-removal events the stream is missing — integrator work on the
  recorder (`cornucopia/`), held for the first QC-green day *after* the 72-hour
  acceptance run completes, because changing the recorder changes the data clock and
  doing it mid-clock would damage the tape it is meant to improve (D-114;
  `docs/turning-point.md` lane B4). Re-adopting measured spreads for those two symbols
  then requires both that fix and a fresh run of the same validation harness scoring
  the reconstruction VALIDATED on the symbol being adopted (RULES Amendment 5).
* The **impact coefficient** is a literature-anchored guess held above its cited band
  until live fills exist (RULES §3; D-068).
* **Maker adverse selection** defaults to the full half-spread until real markouts
  replace it — and the queue-position fill model could not be validated at all from the
  fixture this project holds, because validating a passive fill needs a record of one of
  our own passive orders and the fixture contains only anonymous public prints (D-068;
  §5.4).
* The **time-of-day profile** is flat because the fixture window covered 4 of 24 UTC
  hours and inventing the shape would be worse (Amendment 4, bound 2).
* Even the one **VALIDATED** symbol is validated narrowly: SOL-USD's clean sample is
  small marketable orders against the touch (median $60, 95th percentile $4,391, deepest
  walk three price levels), not the multi-level walk at size where a taker cost model
  earns its keep (§5.4).

An earlier draft of this section said that until the validation reported, every backtest
consumed a cost model *designed* conservative but not yet *proven* unbiased. The
validation has now reported, and on two of three symbols the delivered fills are biased
in the flattering direction. That is the correction this list exists to state; the
superseded wording stands in this file's git history rather than being quietly absent.

## 8.3 Breadth is real but the venues are narrow

D1 is one venue (Kraken spot), chosen deliberately so recorded data and tradeable fills
share a venue (D-036) — at the cost of no funding/open-interest channels until a
derivatives connector exists, deferring H1 and H10's perp framing (SPEC §5 v1.4). D2 is
paper-only by design in v1 (SPEC §4). D3 excludes sports contracts on jurisdiction
grounds (D-002). Conclusions about "crypto perps" generalize only as far as one spot
venue's microstructure resembles them.

## 8.4 The tape has a documented damage history

The recorded dataset's early weeks include dated gaps and incidents (§3.4; D-076–D-081,
D-094). None is hidden; all are visible to the QC audit and excluded honestly from any
window that claims continuity. But data that was never recorded cannot be analyzed, and
the earliest fixture windows are thin (D-096).

## 8.5 What CI green does and does not mean

Test suites requiring native dependencies (ArcticDB, QuantLib, and kin) skip in CI by
deliberate design and run by hand at review instead (D-031; D-088). "CI green" and
"fully tested" diverged once in a way that nearly mattered (a data-destroying tool with
its guard suite skipped — D-087/D-088), which is why hand-running skip-gated suites is
standing review practice. The paper's own build tests are pure-Python precisely to stay
inside the always-run set.

## 8.6 Search breadth is deliberately constrained

Adaptive hyperparameter search is banned until it has its own pre-registered accounting
rule, because it makes the trial count N unknowable in advance (D-095). The cost is
search efficiency: grids only. The benefit is that N — the DSR's denominator — is
registered before execution, provably (D-085). This trade was made on purpose and in
writing.

## 8.7 Scale

Capital rules cap live evidence at small size (RULES §6; SPEC §19). Live results at
~$2,000 scale establish existence, not capacity; capacity claims are made only through
the cost model's size curve (§9) and are labeled estimates.
