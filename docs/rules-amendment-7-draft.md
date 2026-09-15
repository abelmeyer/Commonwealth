# DRAFT — RULES.md Amendment 7: fills credited from Kalshi's backfilled history (awaiting the operator's approval)

**Status: PROPOSED 2026-09-15. Not in RULES.md. Nothing runs on it until the operator
says so and it is appended to RULES.md as a dated amendment (CLAUDE.md: RULES edits are
amendments, never edits of the original text).**

## Why an amendment is needed at all

RULES §3, D3: *"Kalshi's published fee schedule at time of trade; fill only at displayed
size or better."* That rule assumes the order book — our own recorded `kalshi_book`, which
carries size at each level. Kalshi's history endpoints (D-174) hand us every past
15-minute market's outcome, every trade, and 1-minute candles carrying the best bid and
ask — but **not the book's depth**. A run priced from candles cannot show "displayed
size", so under §3 as written it is not a valid gauntlet run. Backfill therefore gives
T-0008 months of settled markets it can be *scored* against, and a cost basis it cannot
yet be *filled* from, until §3 says how.

## Proposed text

> **Amendment 7 — 2026-09-15 — D3 fills from backfilled top-of-book history.**
> For a District 3 tribute whose exit is settlement (no stop, no take-profit, no early
> exit — T-0008 and any sibling with the same structure), and only for such tributes,
> a run over the backfilled `kalshi_candles` channel may credit an entry as follows:
> a YES buy at time *t* fills at the **YES ask close of the 1-minute bucket containing
> *t*, plus 1 cent**, for **at most 1 contract per market**, and only when that bucket
> shows a non-null ask; a bucket with no ask is no fill. The 1-cent surcharge and the
> 1-contract cap stand in for the depth the candle does not show and may be made more
> conservative at any time; making either less conservative requires a further
> amendment justified independently of any strategy's performance (§3's own rule).
> Settlement is credited from `kalshi_resolutions_hist` at the venue's settlement
> price; the fee is Kalshi's published schedule at the fill price (§3). Before any such
> tribute graduates to live capital, the fill assumption must be validated against our
> own recorded `kalshi_book` over at least 500 entries: the recorded ask at the entry
> minute must have been at or below the credited price with displayed size ≥ 1 in at
> least 95% of them, or the assumption is revised upward and the run repeated as a new
> trial.

## What it does not do

It does not touch §1 (holdout), §2 (statistical bars), or any kill criterion; it does
not apply to H12 (market making needs the book, full stop); it does not let a candle
stand in for a stop-loss fill, which is exactly the quantity the census showed the
published bot's edge lives on and which only the book can measure.

## Operator's one decision

Approve as written, approve with a different surcharge/cap (say the numbers), or
decline — in which case T-0008's first run waits for our own tape to accumulate ~500
entries in the [85, 93] band (weeks, at ~40 markets/day across three series).
