**D-xxx · 2026-09-15 · Deribit vol-surface refit: endpoint choice, IV source, honest-empty file layout**

**Context.** Phase 8 (SPEC §13/§14) needed the fitting machinery in
`options_lab/vol_surface.py` (SVI slice/surface fit + arbitrage check, tested
only on synthetic smiles) connected to real Deribit option quotes and run as
a daily, recorded refit. Four things needed a call with no existing precedent
in this codebase to follow exactly: which Deribit public endpoints to poll,
which implied-vol field to fit against, how to define and report a "dropped"
quote, and what the honest-empty contract means for a daily fit rather than a
poll cycle.

**1. Endpoint choice: `get_instruments` + `get_book_summary_by_currency`, not
per-instrument `get_order_book`.**
Options considered: (a) `get_order_book` once per instrument — the only
endpoint that actually carries `bid_iv`/`ask_iv`; (b) `get_book_summary_by_currency`
alone, parsing strike/expiry out of its `instrument_name` string
("BTC-8JAN27-100000-C"); (c) `get_instruments` (structured `strike`,
`expiration_timestamp`, `option_type`) joined with `get_book_summary_by_currency`
(bulk bid/ask/mark_iv/underlying_price) by `instrument_name`.
Chose (c). Deribit lists 1,000+ live option instruments per currency at any
time, so (a) would mean 1,000+ requests per currency per day against a public
rate limit for a job that needs to run once, unattended, at 00:30 UTC — the
pacing/retry machinery in `options_lab/deribit.py` exists mainly to make that
volume safe, and (c) needs it far less: two currencies × two endpoints = four
requests total. (b) was rejected specifically because this project's own
two-timestamp/pandera discipline exists to keep "parse a formatted string for
structured facts" out of the data path; `get_instruments`'s numeric fields
cost one extra request per currency and remove that fragility entirely.

**2. Implied-vol source: `mark_iv`, with bid/ask used only as a liquidity
gate.**
The bulk `get_book_summary_by_currency` response does not carry `bid_iv`/
`ask_iv` — only `get_order_book` does, and (1) already ruled that out on
request volume. The only IV field available in bulk is `mark_iv`, Deribit's
own vol mark, which is what any live Deribit vol-surface consumer reads
regardless. `bid_price`/`ask_price` are used as a **liquidity filter** instead:
a quote is dropped when either is missing or non-positive, even though
`mark_iv` can still be populated on a strike with no real two-sided market — an
IV number with no live market behind it is not evidence of where the smile
actually sits. Every drop is counted and returned per expiry
(`options_lab/quotes.py`'s `SliceQuoteReport`), never silently absorbed.

**3. Forward: Deribit's own `underlying_price`, not spot + a funding
assumption.**
Each book-summary row already carries the forward Deribit computed for that
instrument's expiry (basis-adjusted from the perpetual/index), constant
across strikes of the same expiry. Recomputing it locally would mean
maintaining a second funding-rate model just to disagree with Deribit's own
number for no stated reason. The per-expiry forward is the median of the
`underlying_price` values across that expiry's *usable* strikes (post
liquidity-filter) — a median rather than a mean so one stray row can't move
the whole slice's forward, though in practice every row at one expiry carries
the same value.

**4. Honest-empty semantics for a once-a-day refit.**
The CLAUDE.md doctrine ("a day whose fetch failed is recorded as FAILED, never
as empty/partial") was written for a continuous poller; applied here it also
had to cover a currency whose fetch *succeeds* but leaves no expiry with
`>= min_quotes_per_slice` (5, since raw SVI has five parameters and
`SliceQuotes` itself refuses fewer) usable strikes — treated identically to a
transport failure: `status: "FAILED"`, a `reason` string, no `slices` key. A
FAILED currency never blocks the other (`run_once` fits BTC and ETH
independently and always writes both dated records + both journal lines), and
a FAILED currency never blocks the *record*: the dated JSON file and the
journal line land for it exactly as for an OK currency, just with a different
shape. `flows/vol_surface_flow.py`'s `_main()` exit code mirrors the
day's aggregate `ok` (all currencies OK → 0, any FAILED → 1) rather than
"the script ran without crashing" — matching `flows/qc_flow.py`'s existing
convention (exit code = report health, not process health) so a bad Deribit
day shows up as a failed systemd unit rather than a silent green run. Verified
by hand against the real (network-denied, sandboxed) endpoint: the module logs
the transport failure once per currency, writes two honest FAILED records plus
two FAILED journal lines, and exits 1 — no traceback, no partial file.

**Left open, deliberately (not this track's to decide):**

1. *Journal growth.* `data/vol_surface/journal.jsonl` is append-only forever;
   no rotation/retention policy exists yet. At two lines a day this is not
   urgent, but whoever wires monitoring around it should know it grows
   without bound.
2. *`min_quotes_per_slice` = 5 is a floor, not a tuned choice.* It is the
   minimum raw SVI can be fit from at all (`SliceQuotes` already enforces this
   independently); a stricter liquidity bar (e.g. requiring quotes on both
   sides of the forward) is a methodology call for whoever consumes the
   fitted surface downstream, not this plumbing track.
3. *Currency set* is `("BTC", "ETH")` via `VolSurfaceConfig.currencies`
   (overridable from `.env`); no other Deribit-listed currency was in scope
   per the charter.
4. The research questions explicitly out of scope for this track (variance
   risk premium, skew vs. funding, wiring the fitted surface into the
   Observatory) are untouched — this track only gets real quotes into the
   existing fitter and records the result.

Tests: 27 new (`tests/options_lab/test_deribit.py`: 11, `test_quotes.py`: 9,
`tests/flows/test_vol_surface_flow.py`: 7), all against committed fixtures
under `tests/options_lab/fixtures/deribit/` — no network in any test. Full
`tests/options_lab/` + `tests/flows/` suites: run by hand in a fresh venv
against `requirements-dev.txt` + `requirements-optionslab.txt` (this
environment has no persistent CI to report from) — all green, no regressions,
only the pre-existing exercise-boundary skips in
`test_implied_vol.py`/`test_quantlib_validation_grid.py` (unrelated to this
track). `tests/flows/test_invariants.py` passes unchanged; this module is not
yet listed in that test's `FLOWS_MODULES` tuple (a deliberate non-edit —
`flows/__init__.py` and that test file are outside this track's charter), so
the recorder/alert/capital/writer invariants it enforces do not yet
mechanically cover `flows/vol_surface_flow.py`. Worth the integrator's
attention when merging.
