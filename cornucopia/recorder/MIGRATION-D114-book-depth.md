---
subject: cornucopia/recorder — book_l2 stream becomes reconstructable
decision: D-114 (defect), this change (fix)
status: READY TO DEPLOY — deploy only after the 72h acceptance clock completes
measured: 2026-08-10 against fixtures/real/ (D-096)
---

# Migration note: the book_l2 stream after the D-114 fix

## What changed, in one sentence

The recorder no longer writes the venue's own delta; it writes the difference
between the book it is handed now and the book it last wrote, so every level
that leaves the recorded window produces an explicit `size = 0` row.

**No schema change.** `BOOK_SCHEMA` is untouched — same columns, same dtypes,
same two-timestamp pair. `tests/lookahead/` passes unmodified in substance (the
book sample now comes from the path that actually runs).

## Deploying it

Three settings, all `RECORDER_*` environment variables on the VPS:

| variable | before | after | why |
|---|---|---|---|
| `RECORDER_BOOK_MAX_DEPTH` | `3` | **unset** | It caps the book *cryptofeed itself* keeps, and its truncation is silent and unrecoverable. It was set to 3 on 2026-08-06 to save disk; D-094 proved the next day that retained ArcticDB versions, not data volume, filled the disk — so the cap bought nothing and cost the channel its reconstructability. |
| `RECORDER_BOOK_RECORD_DEPTH` | (did not exist) | `10` (default) | The real storage dial. Safe now: the recorder announces its own evictions. |
| `RECORDER_BOOK_SNAPSHOT_SECONDS` | (did not exist) | `60` (default) | Bounds reader scan-back and the blast radius of a dropped write batch. |

If `RECORDER_BOOK_MAX_DEPTH` is left set, two guards fire:

* a value the venue does not publish (Kraken publishes `[10, 25, 100, 500, 1000]`
  — so `3` fails) is a **hard startup error**, because cryptofeed would round the
  subscription up and truncate its own book down, which is the defect verbatim;
* `book_record_depth > book_max_depth` is a **config validation error**, because
  the recorder would claim a depth it is not subscribed to.

A legal but capped `book_max_depth` still starts, with a WARNING per venue.

**Do not restart the recorder to pick this up while the 72h acceptance clock is
running.** A restart resets the clock (D-094 note 1). This change is reviewed
code waiting for a deployment window, not a hotfix.

## The existing store

**Nothing is rewritten, deleted, or migrated.** The change is forward-only.

**Old and new rows coexist safely in one library.** The schema is identical, so
appends and pandera validation are unaffected, and there is a clean boundary:
the recorder's first callback per instrument after the restart emits a full
snapshot (`previous is None`), and `costs.book.book_state` restarts at the latest
visible snapshot. Therefore:

* any reconstruction with `asof >= first post-restart snapshot` is clean;
* any reconstruction with `asof <` that is exactly as corrupt as it is today.

Record the restart timestamp in `ops/operator-log.md`; it is the line between
legacy and trustworthy book data, and no other marker distinguishes them.

## What the legacy book data is still good for

Measured on `fixtures/real/`, 2026-08-10. Replaying the legacy stream the way
cryptofeed itself did — apply the update, keep only the best 3 — instead of
folding it price-keyed:

| | as shipped (price-keyed fold) | truncating replay |
|---|---|---|
| BTC-USD crossed states at callback boundary | rots to −40 bps in 25 min | **0 of 74,163** |
| BTC-USD trades inside-or-at the touch | 11.4% | **85.6%** |
| SOL-USD trades inside-or-at the touch | 94.4% | **91.9%** |

So the legacy data is far from worthless — but it is not correct either. On
BTC-USD, **5.4% of recorded taker buys print BELOW the replayed best ask** (median
0.68 bps, p95 1.65 bps) and 6.7% of sells above the best bid, which cannot happen
against a right book: it is the signature of cryptofeed's depth-3 model missing
levels the venue still considered live. That residual is the same order as the
spreads being modelled.

Verdict: legacy `book_l2` is usable for **diagnostics and shape**, not for cost
calibration or fill-simulator validation. RULES Amendment 5 (D-117) therefore
stands until BTC/ETH are recalibrated on post-fix data that the AY harness scores
VALIDATED. `trades` is untouched by any of this and was never in question.

## Storage

Measured baseline (D-094 rebuild): 8,984,104 book rows in 0.193 GB = **21.5
B/row**, ≈ 500k rows/symbol/day across the 3 Kraken symbols.

Under the fix, per symbol per day:

* **adds: unchanged.** The recorded stream already contained every top-10 update —
  33–49% of them for prices cryptofeed had discarded. Those become "changes to
  the recorded top 10" instead, roughly one-for-one.
* **removals: this is the cost.** Today 8.6% of BTC rows are removals because
  most were suppressed. A correct stream removes roughly what it adds. Bounded by
  measurement: new-price adds are 72% of adds at depth 3 and fewer at depth 10, so
  total rows land between **1.0× and 1.6×** today's.
* **snapshots: 20 rows per 60 s = ~29k rows/day/symbol**, under 6% of the delta
  volume.

Worst case ≈ 2.5M rows/day ≈ **54 MB/day ≈ 1.6 GB/month**, against a 24 GB disk
currently holding 0.193 GB. Affordable, not free; D-080 archival remains the
long-run answer. If it ever needs cutting, `RECORDER_BOOK_RECORD_DEPTH` is now a
correctness-preserving dial — lowering it costs how deep a backtest can walk and
nothing else. That is the property the old cap did not have.

Note the CPU/bandwidth trade this makes deliberately: with `book_max_depth`
unset, cryptofeed subscribes at the venue's full depth, so the process handles
many more messages than it writes rows for. That is the price of a book model
that is provably lossless, and it is paid in CPU rather than in honesty. If the
VPS cannot carry it, the fallback is `RECORDER_BOOK_MAX_DEPTH=25` (or 100) —
a supported depth comfortably wider than what is recorded — with the residual
risk stated above rather than assumed away.
