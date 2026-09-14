---
title: "What the recorded tape can actually be used for"
date: 2026-09-06
status: measured
related: [D-114, D-117, D-127, D-128, RULES Amendment 5, cornucopia/recorder/MIGRATION-D114-book-depth.md]
---

# What the recorded tape can actually be used for

*Measured 2026-09-06 against the **accepted** window — the 72 hours QC certified
zero-gap for Phase 0 (D-127), 2026-08-09 04:54:47 → 2026-08-12 04:54:47 UTC.
Every number here comes from that data through the project's own instruments,
not from an estimate.*

## The one-paragraph answer

**`trades` is fully usable and clean.** **`book_l2` is not**: on BTC-USD and
ETH-USD the shipped reconstruction produces a *crossed* book — best bid above
best ask — in **120 of 120** sampled states, which is not a degraded book but an
unusable one. SOL-USD is the exception and reconstructs cleanly, but its residual
error is the same size as the spread it would be used to measure, so it does not
unlock cost calibration either. This is the D-114 defect (D-117 / RULES
Amendment 5) confirmed on the accepted window, and it is **forward-fixable but
not backward-fixable**: the fix already merged makes future recording correct and
does nothing for these bytes.

## How the window came off the box

The droplet has ~260 MB free, and `tools/extract_window.py` refuses to run under
400 MB — correctly, since writing the extract is exactly what would finally fill
the disk. `tools/stream_window.py` was written for this: it reads the store in
bounded row-offset chunks and writes an **Arrow IPC stream to stdout**, so the
bytes travel down the SSH pipe and never touch the droplet's filesystem. Arrow
IPC rather than parquet because stdout is not seekable and parquet writes its
footer last.

The extraction is self-verifying: the trade counts it produced —
**BTC 111,073 · ETH 47,065 · SOL 40,694** — match the QC audit's independently
computed per-feed counts exactly, so the slice is provably the accepted window
and not an off-by-one neighbourhood of it.

Local artifacts (gitignored, `data/accepted-window/`):

| file | contents | size |
|---|---|---|
| `trades.parquet` | all 198,832 trades, full 72h, 3 symbols | 4.9 MB |
| `book_l2_3h.parquet` | 2,107,669 book rows, 2026-08-10 12:00–15:00 UTC | 31.4 MB |

## `trades` — clean, and the PIT discipline holds on real data

198,832 trades, **$287.2M** notional over the 72 hours.

| symbol | trades | notional | median size |
|---|---|---|---|
| BTC-USD | 111,073 | $185.0M | 0.000392 |
| ETH-USD | 47,065 | $64.6M | 0.024861 |
| SOL-USD | 40,694 | $37.6M | 0.978510 |

The two-timestamp rule survives contact with reality:

* **0** rows where `known_ts < event_ts` — the ordering the whole lookahead
  defence rests on is not violated once in 198,832 real rows;
* **0** imputed `event_ts` — every trade carries the venue's own timestamp;
* ingest latency (`known_ts − event_ts`): median **41.7 ms**, p95 **76.4 ms**,
  max **7.0 s**. This is a real, measured number where the cost model has been
  using a guess, and it bounds how stale a live signal is at decision time.

Aggressor balance is buy-heavy on all three symbols (BTC 58,289/52,784;
ETH 26,290/20,775; SOL 22,972/17,722) across a window that is not
direction-neutral — a fact about this window, not a signal.

### One defect found

**`trade_id` is NULL on all 198,832 rows.** The column exists in the schema and
is never populated (ArcticDB has been reporting `Column trade_id does not have
non null elements` at every write, unread). Consequences, in order of severity:

1. **No deduplication key.** If a feed reconnect ever replays trades, nothing
   distinguishes a duplicate from a genuine second trade at the same price, size
   and millisecond.
2. **No join key to venue records.** When live fills eventually need
   reconciling against the tape, there is no shared identifier.

Not urgent — nothing depends on it yet — but it is a silent schema-versus-reality
gap of exactly the kind the schema audit exists to catch, and it should be fixed
before the first live fill, not after.

**Root cause (found 2026-09-14): not a recorder bug.** `cornucopia/recorder/
normalize.py` does the right thing — `getattr(trade, "id", None)` — but Kraken's
WebSocket **v1** trade payload is `[price, amount, timestamp, side, order_type,
misc]` and carries no identifier, so cryptofeed's Kraken handler constructs
`Trade(...)` with no `id` at all. Every row is null because the venue never sent
one. Two honest ways to close it, neither taken unilaterally because each is a
reviewed change to the tape's meaning: (a) move to Kraken WebSocket **v2**, whose
trade messages do carry `trade_id` (Tardis's Kraken notes confirm v2 from
2026-07-10) — contingent on the pinned cryptofeed version supporting it;
(b) synthesize a deterministic dedup key from `(venue, symbol, event_ts, price,
size, side)` in a *separately named* column, so a fabricated key is never
mistaken for the venue's. Until one lands, `trade_id` stays null and says so.

## `book_l2` — unusable on BTC and ETH

`costs.book.book_state` is the shipped reconstruction: fold the deltas
price-keyed, restart at the latest snapshot. Sampling 120 `asof` points per
symbol from the last third of the 3-hour slice (so the fold has maximal history):

| symbol | usable states | crossed | median spread of survivors |
|---|---|---|---|
| BTC-USD | **0 / 120** | 120 | — |
| ETH-USD | **0 / 120** | 120 | — |
| SOL-USD | **120 / 120** | 0 | **1.31 bps** |

A crossed book is not a noisy book. There is no best bid and best ask to take a
midpoint between, so *every* quantity derived from it — spread, mid, imbalance,
the L2 walk the fill simulator needs — is undefined rather than imprecise.

Two structural findings explain it, both visible in the raw rows:

* **Zero snapshot rows in the entire slice.** The legacy stream is pure deltas
  with no periodic anchor, so `book_state` folds from the beginning of whatever
  frame it is handed and every stranded level accumulates forever. (The D-114 fix
  adds a snapshot every 60 s precisely to bound this.)
* **100% of book rows carry an imputed `event_ts`.** Only `known_ts` is real on
  this channel. The two-timestamp rule is still satisfied — `known_ts` is what
  features may read — but `event_ts` carries no information here, so anything
  reasoning about venue-side timing on legacy book data is reasoning about a
  fabricated column.

Removal rates track the damage exactly: BTC 9.6% and ETH 12.8% of rows are
removals, SOL only 0.9%. The fast-churning books strand levels; the slow one
mostly does not.

**A truncating replay does not rescue it.** Replaying the way cryptofeed itself
did — apply the update, keep the best 3 per side — was measured on `fixtures/real/`
(2026-08-10) to eliminate crossing. On the accepted window it does not: BTC stays
99.96% crossed at callback boundaries and ETH improves only to 90.51%. Truncation
keeps the *highest* bids, and a stranded high bid is precisely what is never
evicted. The earlier result should be treated as window-specific and not relied on.

### SOL reconstructs — but does not unlock calibration

SOL-USD is genuinely different, and it was falsified rather than assumed. Testing
recorded trades against the reconstructed touch — *a right book cannot show a
taker buy printing below its best ask* — over the slice:

* **128 trades judged, 95.3% consistent with the touch**, agreeing closely with
  the 91.9–94.4% measured independently on `fixtures/real/`;
* **6 impossible prints**, median **1.31 bps** through the touch.

That residual is the same magnitude as SOL's own median spread (1.31 bps). A
measurement whose error equals the quantity being measured cannot calibrate that
quantity, so **RULES Amendment 5 (D-117) stands**: no cost recalibration on
legacy book data, SOL included. SOL's book is good enough for *shape* —
diagnostics, order-book dynamics, sanity — and not for *price*.

## What follows

Usable today, no further work:

* every trades-only analysis on 72 h of certified-clean, PIT-valid data —
  trade-sign imbalance, volume clocks, realized volatility, size distributions,
  inter-arrival statistics, and the measured ingest-latency figure above;
* SOL-USD order-book *shape* work, with the 4.7% impossible-print rate quoted
  alongside any result.

Blocked until the recorder is restarted with the D-114 fix:

* anything requiring a BTC or ETH book — spread, mid, imbalance, the L2 walk;
* cost calibration on any symbol (Amendment 5);
* fill-simulator validation, which needs exactly the book the legacy tape cannot
  provide.

The fix is merged and deployed to the droplet; only the restart is outstanding,
and the restart is gated on disk (see D-128). The line between legacy and
trustworthy book data will be the restart timestamp, recorded in
`ops/operator-log.md` — no other marker distinguishes them.
