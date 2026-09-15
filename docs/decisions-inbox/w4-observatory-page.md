**D-xxx · 2026-09-15 · The Observatory page ships with real content today (RULES §5's tilt
table) while its two journal-fed sections carry their own per-section status inside one `live`
envelope, and the hysteresis reading is a stated cold-start assumption, not a live positioning
read.**

Context: `grep -rln counterfactual capitol` was empty and there was no Observatory page — SPEC
§11's regime rotation and its mandatory dynamic-vs-static counterfactual line had nowhere to
render, and `docs/parallel-tracks.md` chartered W4 to build one from the existing, tested logic
in `observatory/` and `allocator/` (BUILD-ONLY on my side; I did not touch either package).

**Choice 1 — one snapshot, four sub-sections, three different sources.** `observatory.json`
reads three things that have nothing to do with each other operationally: RULES.md §5 (a
committed file, always present in a normal checkout), `observatory.regime_journal.RegimeJournal`
(an append-only journal nothing has written to yet), and a counterfactual journal that does not
exist anywhere in the codebase (see Choice 3). Collapsing all three into one top-level tri-state
status would force a false choice: RULES §5's tilt table is real, committed content today (like
`registry.json`'s slate table), so calling the whole file `empty` or `unavailable` just because
the regime journal is empty would misrepresent the one part of the file that has always been
true. I followed the precedent `datasets.json` (D-154) and `cornucopia.json`'s per-feed rows
already set: the top-level envelope answers "could RULES §5 be read at all", and `regime`,
`hysteresis` and `counterfactual` each carry their own `status`/`note` inside a `live` file.
**Rejected**: a single top-level status derived from the worst sub-section — it would report
`empty` or `unavailable` for a file that, in fact, has a fully quotable, always-available tilt
table, which is exactly the kind of over-eager collapse the honest-empty doctrine warns against
in the other direction (making a real thing look absent, not the usual failure mode of making an
absent thing look real).

**Choice 2 — a package-import failure degrades only the journal-fed sections, never the tilt
table.** `observatory.regime_journal` transitively imports pandas; on a machine where that
import fails, the first version of this builder returned the whole snapshot `unavailable` and
lost the tilt table with it. Caught this myself, in my own sandbox, which happens to lack
network access to install `observatory/`'s dependencies (see the environment note below) — the
same failure mode would hit any real machine with a stripped `requirements-core`. Fixed: the
import failure now degrades `regime` and `hysteresis` to their own `unavailable` sections while
the tilt table and the top-level `live` status stand.

**Choice 3 — a counterfactual-journal path this exporter defines, not one that exists.**
`allocator.counterfactual.compare_dynamic_vs_static` computes the walk-forward comparison on
demand and persists nothing (confirmed: no writer, no path constant, no test fixture anywhere in
the repo references a persisted series). The task's brief was to "make the page ready for it," so
`capitol/export/snapshots.py` defines `COUNTERFACTUAL_JOURNAL_PATH =
"data/allocator/counterfactual_series.jsonl"` (one JSON object per line, matching
`DynamicVsStatic.series()`'s row shape exactly) as **this exporter's own convention** for where
such a journal would live, and reads it if present. Today it is never present, so the section is
honestly `empty` with a note naming the function that would need a persistence wrapper. This is a
convention, not a commitment — the integrator or a future track may choose a different path or
format when Track BB's optimizer actually gets a live-evidence deployment to compare against; if
so, only `COUNTERFACTUAL_JOURNAL_PATH` and `_counterfactual_section`'s row-field list need to
change.

**Choice 4 — the hysteresis section evaluates `allocator.regime.resolve_regime` from a cold
start, and says so.** Nothing in the repo persists the allocator's actual current positioning or
the date of its last structural rotation — that is runtime state a live deployment would hold in
memory or a database row, and no such deployment exists yet (the allocator ships BUILD-ONLY per
D-095/D-037, capital-gated). So `_hysteresis_section` calls `resolve_regime` with
`current_regime=None, last_rotation_on=None` on every export, using only the journal's own
history. This means `eligible_for_tilt` answers "has the latest label persisted long enough on
its own to justify an initial tilt" — the persistence half of the gate — and **cannot** answer
the rotation-cap half (`≤ 1 structural rotation / 2 weeks`), because that check needs a
`last_rotation_on` this system does not remember. The page and `capitol/CONTRACT.md` both say
this plainly rather than silently answering only half the question. Flagging this explicitly for
the integrator: if a future track adds a place to persist the allocator's live positioning (e.g.
an allocator-side journal analogous to the regime journal), `_hysteresis_section` should read it
instead of assuming a cold start — this is the one piece of the page that is honest today but
structurally incomplete until that exists.

**Choice 5 — a regime-journal failure reports the exception type, never the on-disk path.** The
task brief was explicit and stricter than CONTRACT rule 6's literal text (which only forbids
*absolute home* paths; the journal's path is a relative `data/observatory/regime_readings.jsonl`
under the repo). `RegimeJournal.status()`'s own note embeds `self.path` for a human debugging on
the machine that ran the export; `_regime_section` in `capitol/export/snapshots.py` instead calls
`journal.verify()` and `journal.records()` directly and builds its own note from
`type(exc).__name__` only, so a published snapshot never carries even a relative in-repo path.
Not a defect in `observatory/` — `RegimeJournal`'s own path-bearing note is correct and useful
for its actual callers (an operator's terminal); this is a stricter rule for one specific
published artifact.

**No defect found in `observatory/` or `allocator/`.** Both packages behaved exactly as their own
docstrings and tests describe; the only friction was the absence of a counterfactual persistence
layer, which is a known, previously-flagged scope boundary (Track BB's charter: "the dynamic-vs-
static counterfactual series Mission Control's line consumes" — built, but never asked to persist
it) rather than a bug.

**Environment note for the integrator, not a design decision.** This sandbox's outbound network
reaches `pypi.org` (index) but every attempt to download an actual package from
`files.pythonhosted.org` timed out at 0 bytes after 60s, confirmed with plain `curl` independent
of pip — so `pandas`, `pydantic`, `numpy`, and `pytest` could not be installed here, and neither
could `playwright` (Chromium itself is preinstalled at `/opt/pw-browsers` but the Python
`playwright` package is not). Concretely this means I could **not** run
`python -m pytest tests/capitol tests/capitol_site tests/lookahead` or
`python tools/capitol_layout_audit.py` in this container. What I did instead, and what I'm asking
the integrator to confirm by actually running the suites:

1. Loaded `capitol/export/local_sources.py`, `capitol/export/snapshots.py`,
   `capitol/export/envelope.py`, and `allocator/regime.py` + `allocator/errors.py` directly via
   `importlib.util.spec_from_file_location`, bypassing the `pydantic`-dependent
   `capitol.export.config` and the `numpy`-dependent `allocator/__init__.py`, with small stub
   modules standing in for `capitol.export.config`/`readers`. This let me run
   `build_observatory` end-to-end against the real repo checkout and against a bare empty
   directory, and validate every emitted document against `tests/capitol/_schema.py`'s validator
   and the new `observatory.schema.json` — all passing, including CONTRACT rule 5 (no
   measurement in an `unavailable` document) and the honest-empty/unavailable distinction.
2. Extracted `_regime_section`, `_hysteresis_section`, and `_counterfactual_section` and ran them
   directly against hand-built fakes (a fake journal with controllable `verify()`/`records()`
   behaviour, synthetic `RegimeObservation` histories, and temp-file counterfactual journals) —
   these are the same cases written up as `tests/capitol/test_observatory_snapshot.py`, and I ran
   every one of them this way before committing the test file, so the numbers in the test file
   (e.g. `earliest_persistence_met_date == "2026-09-14"` for a 3/5-day case starting 2026-09-12)
   are not guesses.
3. `node` (v22) is present and unaffected by the pip issue, and `capitol/site/js/*.js` has no
   npm dependencies, so I ran the real shipped JavaScript directly (`tests/capitol_site/harness.js`
   against all three fixture worlds) to render every page, including the new `observatory.html`,
   and checked: no `undefined`/`[object Object]`/`NaN` leakage, the alert chip present everywhere,
   no duplicate element ids, every rendered `href` passing `mirror.py`'s `safe_href`, the
   strict-JSON `rules.js` block still parsing, and `empty` vs `unavailable` rendering
   byte-different text (not just different statuses) on the Observatory page specifically. I could
   not verify actual browser layout (overflow, text-size floors, phone-width behaviour) since that
   needs `playwright`; the new CSS reuses existing, already-audited classes (`.panel`, `.trail`,
   `.lcard`, `.chip`, `.meter`, `.clock-ring`, `.table-scroll`) almost entirely, with a handful of
   new rules (`.obs-*`, `.cf-*`) using `max-width`/`flex-wrap`/the project's existing 1200px
   breakpoint, but **please run `python tools/capitol_layout_audit.py` before merge** — I have not
   been able to.
4. I made zero changes to any file `tests/lookahead` audits (`cornucopia/`, `arena/`, or anything
   else under lookahead's scope) — my diff is confined to `capitol/`, `tests/capitol*`,
   `tools/capitol_layout_audit.py`. That suite is untouched by construction, not merely "probably
   fine," but I could not run it to confirm it is still green on `main` plus this diff.
