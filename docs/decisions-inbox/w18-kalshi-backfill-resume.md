**D-200 · 2026-09-27 · The Kalshi backfill retries network hiccups and resumes from where it stopped, instead of counting a DNS blip as a permanent failure.**

Plain-language summary: the Mac's fourth attempt at pulling Kalshi's market
history finished the Bitcoin series, but marked 2,682 of its 2,848 markets as
"failed" — not because anything was wrong with them, but because the wifi (or
the venue, or the OS's DNS resolver) briefly hiccuped while asking about each
one, and the code gave up on that market the instant that happened. The other
two series (Ethereum, Solana) never even got a first market, because the
whole program crashed the moment the Bitcoin series hit one of these hiccups
badly enough. This decision adds two things: (1) "try again in a moment" for
exactly the kind of failure a brief network hiccup causes, and (2) "remember
what's already done" so that if a run is killed partway through — by a
runner's time limit, a laptop going to sleep, whatever — starting it again
does not waste hours re-fetching the markets it already had.

Context: `cornucopia/kalshi/backfill.py` fetches Kalshi's settled-market
history and writes it to a local research store. `KalshiClient` (which we did
NOT touch — see Options) already retries HTTP 429/5xx, but a DNS resolution
failure, a TLS handshake timeout, or a plain connection reset are different
exception classes it never classifies as retryable, so they propagated
straight through the backfiller's single per-market `try/except`, which
counted the market FAILED and moved on. Two things followed from that: (a) a
transient blip permanently cost that market for the whole run (worse the
flakier the Mac's network was that hour — hence 2,682/2,848), and (b) the ONE
call outside that per-market guard, the initial "list of settled markets"
call for a whole series, had no guard at all — if it hit the same kind of
error, it took down the entire process (`main()`'s per-series loop only
caught `BackfillOverlap`, nothing else), which is the most likely explanation
for why KXETH15M and KXSOL15M never started after KXBTC15M.

Options considered:
1. **Fix retry inside `KalshiClient` (`cornucopia/kalshi/client.py`).** Natural
   home for HTTP-transport retry logic, since it already has a similar retry
   loop for rate limiting. **Rejected for this change**: the assignment
   scoped this work to `backfill.py` only, specifically to keep the poller's
   and live client's tested behavior untouched while fixing the offline tool.
   A wrapper in `backfill.py` gets the same effect (it wraps the exact calls
   `backfill.py` makes) without touching shared, live-path code.
2. **Retry every exception, unconditionally.** Simplest to write, but wrong:
   a 404 or a schema/parse error is the venue's or our own actual answer, not
   a hiccup, and retrying it burns the attempt budget on something no retry
   ever fixes, and it hides real bugs (like a genuinely broken ticker) behind
   a five-attempt delay before reporting them.
3. **Chosen: classify transient vs. not, retry only the former, bounded.**
   `_is_transient()` treats DNS failures (`socket.gaierror`), TLS/SSL errors,
   connection resets/refusals/timeouts, `http.client` transport faults, and
   an `HTTPError` whose status is 429 or 5xx as worth retrying; anything else
   (a resolved 4xx, `ValueError`/`KeyError` from bad data) is raised
   immediately. `_retry_transient()` wraps `settled_markets`, `trades`, and
   `candlesticks` calls with up to 5 attempts, exponential backoff
   (`base_delay * 2**attempt`) plus jitter, using an injectable `sleep` so
   tests run instantly.
4. **Resume: skip a market once its RESOLUTION is written, vs. treat
   resolution and history as two separate questions.** The charter for this
   work said, literally, "skip markets whose resolution is already in
   `kalshi_resolutions_hist`." **That literal wording is wrong, and it is
   worth being plain about why, since it would have shipped a bug disguised
   as a fix.** `backfill_series` writes an outcome row for EVERY settled
   market BEFORE any per-market trades/candles fetch (`# Outcomes first, for
   every market, before any per-market history`, a deliberate D-151 choice —
   the outcome a D3 tribute is judged on must not depend on a trades page
   succeeding). That means the exact run this decision is fixing — one where
   2,682 of 2,848 markets failed their OWN history — still wrote a
   resolution for every single one of those 2,682 markets. Skipping on
   "already resolved" would have skipped fetching history for precisely the
   markets that still need it, on every future run, forever: a resume that
   silently makes the damage permanent instead of fixing it. **Chosen
   instead**: track resolution-presence and history-completeness
   SEPARATELY, both read once per series via `list_feeds` (a metadata
   listing, not a data read, on the same `ArcticStore`/`MemoryStore` duck
   type District 2 already uses — no new store code, no edit to
   `recorder/storage.py`):
   - `kalshi_resolutions_hist` presence gates ONLY the resolution write (no
     duplicate row for a market already resolved) — it has no bearing on
     whether that market's history gets fetched.
   - `kalshi_candles` presence is the "this market's history is fully done"
     signal, because candles is the LAST thing the per-market loop writes;
     if a market has candles, it necessarily got through trades first on
     whatever run wrote them. Only a market with candles already present is
     skipped from the per-market loop outright.
   - `kalshi_trades_hist` presence is checked independently, one level
     finer: a market that is NOT fully done (no candles) but DOES already
     have a trades feed (trades landed, then the run died before candles) has
     its trades fetch skipped — never re-fetched, never duplicated — and
     only its candles fetched. This is the case the first design missed
     entirely: "has a resolution" is not "has trades" is not "has candles",
     and conflating any two of them risks either skipping owed work or
     duplicating landed work.
   ArcticDB only appends, so any of these being wrong means doubled rows;
   resume makes each specific "already have this" question its own check
   instead of one flag standing in for three different states.
5. **Per-series isolation in `main()`: abort the whole run vs. isolate one
   series' failure.** Previously, `BackfillOverlap` on ANY series (e.g., an
   already-completed one, re-listed in a later chunk's `--series` argument)
   returned exit code 64 immediately, without even attempting the other
   series in the list — which defeats resuming a multi-series run after a
   partial success. Same for any other uncaught exception. **Chosen**: catch
   both per series, print what happened, and continue to the next series;
   the run's exit code still reflects the worst thing that happened
   (64 if any series was refused, else 1 if anything failed, else 0).

Reasoning: none of this required touching `client.py`, `poller.py`,
`config.py`, or the store's write path — the fix lives entirely at the
boundary `backfill.py` already owns (its own per-market/per-series loop, its
own retry wrapper, and a read-only peek at its own store via the same
reader interface District 2 already established). `--force` and the ledger's
overlap-refusal are untouched: a run that completed cleanly is still refused
on retry without `--force`, exactly as before; resume only helps a run that
was interrupted BEFORE it finished (no ledger entry was ever written for
that attempt, since `ledger.record()` is the last line of `backfill_series`),
which is exactly the case that needed help and never needed `--force`.

New `SeriesStats` fields: `skipped_resolution_already_written` (a market
whose outcome row already existed — no bearing on its history),
`skipped_history_already_written` (a market whose candles already existed —
fully done, nothing fetched for it at all), `fetched` (a computed property:
`markets - skipped_history_already_written - failed_markets`), and
`failure_classes` (a `{exception class name: count}` map, so a report reads
"3 URLError, 1 ValueError" instead of scanning twenty freeform failure
strings by eye). The two skip counts are reported separately, on purpose:
a run where `skipped_resolution_already_written` is high but
`skipped_history_already_written` is low is exactly the attempt-three
signature — outcomes landed, history mostly did not — and the two numbers
being different is itself the signal that a prior run died partway through
history rather than before it started.

A regression test in `tests/cornucopia/test_kalshi_backfill.py`
(`test_resume_reproduces_attempt_three_resolutions_for_everyone_history_for_only_some`)
seeds a store in exactly the attempt-three shape (both markets resolved,
only one with candles) and asserts the market missing history is still
fetched, and that nothing already stored is written a second time.

**What the reviewer should verify:** the transient-vs-not exception list in
`_is_transient()` (`cornucopia/kalshi/backfill.py`) — currently
`socket.gaierror`, `ssl.SSLError`, `ConnectionError`, `TimeoutError`,
`http.client.HTTPException`, `urllib.error.URLError` (non-HTTP transport
failures), and an `HTTPError`/any exception judged by `is_rate_limited()`
(429 or a `.code` in 500–599, or "429"/"Too Many Requests" in the message,
reusing `client.py`'s own existing classifier read-only). If the real venue
raises some other transient shape under real network conditions this list
does not cover, it is a one-line addition to `_TRANSIENT_TRANSPORT_ERRORS`.

(Drafted by worker W18.)

Integrator note (foreman, 2026-09-27, at merge, per D-208): three changes before merge, all in `cornucopia/kalshi/backfill.py`.
(1) Resume now lists feeds through the writer's own `arcticdb.Arctic` instance (`_ArcticFeedListing`), not a second `ArcticStore(uri)`. The second `Arctic(uri)` opened the same LMDB path twice in one process, which arcticdb 6.26 warns is unsupported.
(2) The ledger's window-level overlap refusal now applies only when there is no store to resume from. With resume, progress is tracked per market (candles written means the history is done, trades written means only candles are owed, a written resolution is never re-written). So re-running an overlapping window cannot double a row, and it is how the markets a prior run failed get retried without `--force`. That is the case of attempt four's 2,682 KXBTC15M failures.
(3) The exit code is 64 only when every requested series was refused. A partial refusal is reported on the summary line (`REFUSED_series=N`) and no longer masks the result of the series that did run. This supersedes the "64 if any series was refused" sentence above.
Tests cover all three changes. The test that pinned the old exit code now pins D-208's.
