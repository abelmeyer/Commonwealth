**D-202 · 2026-09-27 · The Testing page wires `dsr.json` into the existing per-tribute barline (D-137's stub) rather than building a second, parallel table of judged tributes**

Context: the exporter (D-185/D-137 C22) already builds `dsr.json` — one row per
currently judged/ALIVE tribute, carrying its N and DSR at judgment vs. today,
a `clears|decayed|unreadable|error` status, and (for anything but a clean
`clears`) a `detail` reason. `capitol/site/js/render.js`'s `strategyCard`
already carried a `.barline` with hard-coded MISSING placeholders for exactly
this ("bar then", "bar today", "still clears") and a comment naming it "D-137's
'N at judgment · bar then · bar today'" — this track's job was to make that
line real.

Two shapes were open: (a) a wholly separate table/section under Testing,
keyed by `dsr.json`'s own rows, independent of the strategy cards built from
`tributes.json`/`verdicts.json`; or (b) wire `dsr.json` into the existing
barline via a `tribute_id`-keyed lookup, the same `byTribute` pattern
`factors.json` already uses on the Tributes page (D-010's precedent: a
report keyed by tribute id, joined onto the card that already exists for that
tribute, never replacing or duplicating its judgment-time facts).

**Chosen: (b).** Reasoning:
- The barline already existed for exactly this fact and was the one piece of
  the Testing page visibly unfinished (fixed dashes regardless of input) —
  finishing it is smaller and less confusing to a reviewer than adding a
  second per-tribute list that would show almost the same rows a second time.
- `dsr.json`'s rows are already exactly "the judged tributes the nightly
  sweep covers", so no separate honest-empty logic was needed at the row
  level — only one section-level fact needs to be said once: whether the
  re-check has ever run at all, or has run and found nothing to re-score
  (both render as the same one sentence per CONTRACT rule 3 — the exporter's
  `status` does not distinguish them, so the page must not invent a
  distinction it does not carry).
- A judged tribute the sweep has **not yet covered** (no row for its id) gets
  its own honest phrase, "not yet re-checked" — distinct from "not judged"
  (the tribute has no verdict) and from a fabricated status — because
  "no evidence yet" and "no trial yet" are different facts.

What shipped: `capitol/site/js/viewmodel.js` gained `dsr(raw)`/`dsrRow(raw)`
(mirroring `factors()`'s shape and CONTRACT rule 5 — omitted numeric fields
render `—`, never `0`); `testing(files)` now carries `dsr: dsr(files.dsr)`.
`boot.js` added `"dsr"` to `SNAPSHOTS` and to `PAGE_NEEDS.testing` (it was
missing entirely — the page could not have fetched the file at all before
this). `render.js` added `dsrRunNote()` (the section-level honest-empty /
could-not-read block, with the run's own timestamp) and `dsrBarBits()` (the
per-card row: N and DSR at judgment → today, the status chip, `frozen`, and
the `detail` reason whenever one is carried), wired into `strategyCard()` and
into a new "The standing DSR re-check" sub-section on the Testing page.
`rules.js` gained a `dsr_status` chip table (`clears|decayed|unreadable|
error|unknown`) and a `standing DSR re-check` glossary entry carrying the
plain-English line the task specified verbatim: "the bar rises with every new
trial in the same family, so a pass is re-checked nightly."

Not touched: `capitol/export/snapshots.py` (`build_dsr`/`_dsr_row`) and
`flows/dsr_recheck_flow.py` — already built by a prior track; this one is
read-only site wiring. `verdictsModel`/the eight-gate rail are unchanged;
the DSR gate's judgment-time value (`verdicts.json`) and the standing
re-check's value (`dsr.json`) stay two files that are free to disagree, for
the same reason D-010 keeps `factors.json` separate from `verdicts.json`.

Tests: `tests/capitol_site/test_dsr_render.py` (5 cases: honest-empty,
unavailable-distinct-from-empty, live clears/decayed/unreadable with the
reason and the N/DSR transition visible, "not yet re-checked" for an
uncovered judged tribute, and the glossary line reaching the page). Full
`tests/capitol_site/` suite (684 cases total, up from 679, all green).
