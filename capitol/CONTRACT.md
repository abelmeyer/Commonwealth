# The Capitol snapshot contract — v1.6 (BINDING)

*Written by the integrator 2026-08-11 so the exporter and the site can be
built in parallel without drift. Both halves are written against THIS file.
Changing it is a reviewed commit, not a unilateral edit.*

*v1.5 (2026-09-15): adds `factors.json` (SPEC §11 factor attribution).*
*v1.6 (2026-09-22): adds `dsr.json` (RULES §2 standing re-check, D-137 C22).*

## Rules that hold for every file

1. Every snapshot is written to `data/capitol/` (gitignored) as
   `<name>.json`, UTF-8, `indent=2`, **keys sorted**, newline-terminated —
   byte-stable across runs given identical inputs (no dict-order or clock
   nondeterminism beyond `generated_at_utc`).
2. Every file has exactly this envelope:

```json
{
  "schema_version": 1,
  "name": "tributes",
  "provenance": {
    "generated_at_utc": "2026-08-11T00:20:00Z",
    "git_sha": "cc32648a0c86d0e4fc87c7b00b8fad469b06e629",
    "git_dirty": false,
    "source": "git manifests: tributes/**/*.md",
    "as_of": "2026-08-11T00:19:58Z",
    "status": "live | empty | unavailable",
    "note": "human sentence; REQUIRED when status != live"
  },
  "data": { }
}
```

3. **`status` semantics — the honesty rule made machine-readable.**
   `live` = real records present. `empty` = the source works and truthfully
   holds nothing yet (`note` states the milestone that fills it, e.g. "no
   verdict yet — first gauntlet run expected after the 72h acceptance").
   `unavailable` = the source could not be read (`note` states why, e.g. "no
   Supabase credentials configured"). **`empty` and `unavailable` are never
   collapsed** — "nothing happened" and "we could not look" are different
   facts and the site renders them differently.
4. **A missing source is never a missing file.** The exporter always writes
   every file in the list below, so the site never guesses.
5. `data` collections are always present, possibly `[]`/`{}`. **No `null`
   where a number is expected — omit the key instead**, and the site renders
   `—`. Never invent a zero.
6. No credential, hostname, IP, token, or absolute home path may appear in
   any snapshot (an exporter test asserts this).

## The files

### `meta.json`
`data`: `{"files": [{"name": str, "status": "live|empty|unavailable", "rows": int, "note": str|omitted}], "clock": {"started_utc": str|omitted, "completes_utc": str|omitted, "elapsed_hours": num|omitted, "accepted": bool}}`
The site's freshness banner and the map's center read this first.

### `arena_map.json` — the landing page (see docs/visual-layer.md §"The Arena Map")
`data`:
```
{"center": {"label": "Cornucopia", "sublabel": "the recorded tape",
            "motes": int,            // one per clean recording day-feed
            "state": "dark|awaiting|live"},
 "zones": [{"id": "gauntlet", "label": "GAUNTLET", "sublabel": "eight gates, one verdict",
            "href": "gauntlet.html", "state": "dark|awaiting|live",
            "milestone": "lights at the first judged tribute",
            "dots": [{"kind": "filled|hollow|accent", "label": str,
                      "milestone": str|omitted, "href": str|omitted}]}]}
```
Zone ids, in ring order: `cornucopia_feeds`, `arena`, `gauntlet`, `bench`,
`cryochamber`, `graveyard`, `victors_village`, `observatory`, `ledger`.
`dots` may be empty; a zone with no records is `awaiting` with `milestone`
set, never hidden. **`filled` = a real record; `hollow` = a slot that does
not exist yet (its `milestone` says what fills it); `accent` = touched in the
last 24h.**

### `alerts.json` (v1.4, 2026-09-12) — what needs a human

Derived, like `arena_map.json`: it opens nothing and asks nobody, so the board
and the pages it summarises can never disagree about the same fact. `data`
carries `state` (`blocking` / `warn` / `clear` — the worst thing currently
true), `counts`, and `alerts[]`, each with an `id`, a `severity`, a `title`,
what it `means` in the operator's own language, what to `do` about it naming a
runbook section, and `where` — the machine whose answer counts.

**A check that could not be made raises an alert of its own.** An unreadable
recorder, an absent audit, a missing input: each becomes a `warn` worded as
ignorance rather than passing quietly. The failure this file exists to prevent
is a calm green word over a dead tape, and the cheapest way to build one is to
score an absent input as a pass. The status is therefore always `live`: "we
checked and nothing needs you" is an answer, not an absence, and `clear` is
only ever reached by checks that actually ran.

### `cornucopia.json`
`data`: `{"latest_report": {"date": str, "ok": bool, "gap_count": int, "missing_feeds": [str], "edge_notes": [str]} | {}, "recent_reports": [{"date": str, "ok": bool, "gap_count": int}], "feeds": [{"venue": str, "symbol": str, "channel": str, "expected": bool, "last_seen_utc": str|omitted}]}`
Source: `data/qc/*.md` parsed defensively — **an unparseable report is its own
alarm state** (`status: "unavailable"`, `note` naming the file), never silence.

### `recorder.json` (v1.2, 2026-09-12)
`data`: `{"as_of": str|omitted, "feeds": [{"venue": str, "channel": str, "symbol": str, "expected": bool, "state": "live|late|silent|off|never", "tolerance_seconds": num, "last_known_utc": str|omitted, "age_seconds": num|omitted}]}`
Source: the ArcticDB store itself — the newest row per feed, aged against the
QC audit's own per-channel tolerances (`live` ≤ 1×, `late` ≤ 10×, `silent`
beyond; `never` = an expected feed with no row ever; `off` = a channel under
`paused_channels` in the universe file — a decision, never an outage, C25).
Expected feeds (the D1 universe) come first, then everything else on disk.
**`unavailable` on any machine without the store** (the home node, CI): "we
could not look", never "nothing is recording". `empty` only when the store
opened and lists no feed. Truthful only on the recorder node — which is why
the exporter can also fetch this file from the droplet (`--recorder-url`).

### `tributes.json`
`data`: `{"tributes": [{"id", "name", "status", "family", "district", "mechanism" (VERBATIM, never truncated in the snapshot), "predicted_sign", "horizon", "kill_criteria": {...}, "holdout_period", "trials_at_entry", "manifest_path"}]}`

### `verdicts.json`
`data`: `{"verdicts": [{"tribute_id", "outcome", "dsr"?, "pbo"?, "raw_sharpe"?, "n_trials"?, "holdout_status", "graduation_blockers": [str], "gates": [{"gate", "spec_step": int, "status", "threshold"?, "comparison"?}]}]}`
Gates in canonical SPEC §8 order: llm_audit, purged_cv, dsr, pbo,
regime_splits, sensitivity, prosecutor, holdout.

### `dsr.json` (v1.6, 2026-09-22)

`data`: `{"rows": [{"tribute_id", "status", "family"?, "district"?, "n_at_judgment"?, "dsr_at_judgment"?, "n_today"?, "dsr_today"?, "still_clears"?, "frozen"?, "detail"?}]}`
RULES §2's DSR bar is a STANDING condition ("N = full MLflow trial count for
its family+district scope"), not a one-time check at judgment: every later
trial anyone spends in the same scope raises N and can push an already-judged
tribute below 0.80 with no new evidence about it (D-137's work item C22).
`flows.dsr_recheck_flow` is the nightly sweep; source: its own latest artifact
under `data/flows/dsr_recheck/` (`flows/artifacts.py` — the same directory
bench/reconcile persist theirs in), never Supabase directly. `status` per row
is one of `clears | decayed | unreadable | error` (never `null`); the numeric
keys (`n_today`, `dsr_today`, `still_clears`) are OMITTED, never written
`null`, whenever a row could not be recomputed — "not recomputed" and
"recomputed to zero" are different facts about a tribute's bar (rule 5).
`unavailable` = no `data/flows/` tree exists on this machine at all ("never
run here" — mirrors `tributes.json`'s treatment of a missing `tributes/`
directory); `empty` = a `data/flows/` tree exists but the loop has never
written a `dsr_recheck` artifact, or its last run found no tribute currently
judged/ALIVE.

### `factors.json` (v1.0, 2026-09-15)
`data`: `{"factors": [{"tribute_id", "ran": bool, "error"?, "alpha"?, "loadings"?: {"market", "size", "momentum", "carry"}, "r_squared"?, "factor_contribution"?: {"market", "size", "momentum", "carry"}, "residual_contribution"?, "total_return"?, "n_periods"?, "is_repackaged_beta"?}]}`
Source: `supabase (read-only): public.verdicts.stats.attribution` — the same
table `verdicts.json` reads, projecting the `attribution` object
`funnel.attribution` (SPEC §11, D-010) files inside a verdict row's `stats`
JSON. **D-010 is absolute: attribution is a report, never a verdict input** —
it runs strictly after the verdict and a failure inside it can never change
one, which is exactly why this is its own file rather than a field folded
into `verdicts.json`: the two must be able to disagree about how many rows
they carry (a verdict with no attribution artifact is a row in `verdicts.json`
and simply absent from this one) without either file lying about the other.
A verdict row is a row in `factors.json` only when the funnel actually filed
an `attribution` artifact for it — never backfilled. `ran: false` means
attribution genuinely ran and could not compute (its own honest-empty case,
e.g. District 1's universe today is smaller than the four-factor slate);
`error` names why. `status: "empty"` reads "no tribute has been judged yet",
which is a different fact from `status: "unavailable"` ("could not read
`public.verdicts`") — CONTRACT rule 3, same as `verdicts.json`.

### `calibration.json`
`data`: `{"symbols": [{"symbol", "fields": [{"field", "guess"?, "measured"?, "applied"?, "status", "reason"}]}]}`
Source: `costs.calibration_report.build_calibration_report()`. Statuses
include `applied`, `withheld_rules3`, `not_estimable`, `applied_amendment4`,
`rescinded_amendment5` — the trail is the exhibit.

### `fillsim.json`
`data`: `{"symbols": [{"symbol", "verdict", "sweeps": int, "clean": int, "clean_pct": num, "median_optimism_bps": num, "mean_optimism_bps": num, "pct_optimistic": num}], "root_cause": str, "report_path": str}`
Source: parse `tests/fillsim_validation/REPORT.md` (committed; do not re-run
the study).

### `safeguards.json`
`data`: `{"suites": [{"name", "status": "green|red|unknown", "source"}], "findings": [{"id", "title", "severity", "status": "open|closed", "where", "closed_by"?}]}`
Sources: `docs/redteam-report.md` (findings register, H1 closed / H2 open)
and repo facts. **Do NOT call the GitHub API** — no network in the exporter.

### `spend.json`
`data`: `{"months": [{"month", "total_usd", "by_category": {str: num}}], "run_rate_usd"?, "gate_tripped": bool, "streak_months": int, "malformed_lines": [str], "subscriptions": [{"name", "plan", "status", "note", "amount_usd"?, "since"?}], "lines": [{"date", "category", "amount_usd", "estimate": bool, "note", "file"}]}`
Source: `bursar.report.mission_control_summary` over `ledger/*.md`.
Malformed lines are **reported, never dropped** (bursar's own invariant).
`subscriptions` (v1.1, 2026-09-10) is the standing-services table in
`ledger/README.md`; a plan with no dollar figure carries **no** `amount_usd`
(never a zero). `lines` is every parsed row, newest first, from the same
parser the totals use — a row shown is a row counted.

### `registry.json` (v1.1, 2026-09-10)
`data`: `{"hypotheses": [{"id", "title", "district", "mechanism", "predicted_sign", "added_by", "registered"}], "amendments": [{"number": int, "date", "title", "summary"}], "holdout": [{"district", "period"}], "registered_at"?}`
Source: `RULES.md` — the §4 slate table, every `Amendment N` heading or bold
paragraph (and the hypothesis tables under them, attributed by `added_by`),
the §1 holdout table. **Verbatim cells, never summarised**: a re-worded
mechanism sketch would be a second registration. `status: "empty"` only when
RULES.md exists and has no slate table; `unavailable` when it cannot be read.

### `datasets.json` (v1.3, 2026-09-12)
`data`: `{"access": str, "sentence": str, "datasets": [{"id", "label", "library", "what", "used_for", "access", "note", "status": "ready|licensed|unavailable", "status_note"?, "district"?, "hypotheses": [str]?, "evidence"?, "holdout": {"district", "start", "end", "refused_at_source"}?, "coverage": {"listing_intervals", "distinct_tickers"?, "with_delisting_date"?, "first_listed"?, "last_listed"?}?}]}`
Source: `docs/wrds.md` — its library table and the Present/Absent verdict its
preflight wrote — joined to whatever local artefact this machine holds.

The research datasets District 2 holds an academic licence to **query**, and
does not record. There is no feed here and there never will be: CRSP is read
when a study runs, and D2 is paper-only by design (SPEC §4, D-142). The
per-dataset `status` keeps three facts apart, for the same reason rule 3 keeps
`empty` and `unavailable` apart: `ready` = a local artefact on this machine
proves the query runs; `licensed` = credentials are configured here and nothing
has been pulled yet; `unavailable` = no credentials on this machine, so **we
could not look** — the state in CI and on the droplet, and never a claim that
the dataset is unlicensed.

**The licence is a constraint on this file, not a note in it.** It is published.
**No CRSP row, ticker, symbol or permno may appear anywhere in it** (D-142,
academic licence: research only, no redistribution). `coverage` is therefore
counts and date spans exclusively, computed from aggregates by
`local_sources.read_d2_universe_summary`, whose schema closes the object so an
added key cannot smuggle an identifier through;
`tests/capitol/test_research_datasets.py` builds the snapshot over a table of
recognisable tickers and asserts none reaches the serialised JSON. Every
dataset restates the access line ("licensed academic — research only, never
traded") and the holdout window RULES §1 fixes for D2 (2024-07-01 → 2026-06-30),
which `districts/d2/wrds_source.py` refuses *before any SQL is sent*.

### `observatory.json` (v1.5, 2026-09-15) — SPEC §11 regime rotation, §14 Observatory page
`data`:
```
{"tilt_table": {"rows": [{"regime": str, "gross": str, "family_tilts": str}],
                "hysteresis_text"?: str, "persistence_days_required"?: int,
                "min_days_between_rotations"?: int, "max_rotations_per_window"?: int,
                "is_placeholder"?: bool, "placeholder_note"?: str},
 "regime": {"status"?: "live|empty|unavailable", "note"?: str, "label"?: str,
            "confidence"?: num, "as_of"?: str, "known_ts"?: str, "explanation"?: str},
 "hysteresis": {"status"?: "live|empty|unavailable", "note"?: str,
                "persistence_days_required"?: int, "min_days_between_rotations"?: int,
                "days_persisted"?: int, "eligible_for_tilt"?: bool, "reason"?: str,
                "candidate_regime"?: str, "effective_regime"?: str,
                "earliest_persistence_met_date"?: str},
 "counterfactual": {"status"?: "live|empty|unavailable", "note"?: str,
                     "series"?: [{"known_ts", "decision_ts", "dynamic_return", "static_return",
                                  "dynamic_equity", "static_equity", "dynamic_minus_static"}],
                     "gap"?: num}}
```
Sources: RULES.md §5 (the tilt table, parsed — never retyped — plus the persistence/rotation-cap
numbers stated in its own prose, and the ⟦bracketed⟧ aside that marks them placeholders until a
Phase 7 amendment); `observatory.regime_journal.RegimeJournal` for the latest reading;
`allocator.regime.resolve_regime` for the hysteresis gate's state, evaluated over the journal's
own history; a counterfactual journal at `data/allocator/counterfactual_series.jsonl` — a
convention this exporter defines so the page is ready the day something writes to it, since
`allocator.counterfactual.compare_dynamic_vs_static` computes the walk-forward comparison on
demand today and persists nothing.

**This file carries per-section status inside a `live` envelope**, the same pattern
`datasets.json` (D-154) and `cornucopia.json`'s per-feed rows already use: the top-level
`status` reflects whether RULES §5 itself could be read (its tilt table is real, committed
content, always present in a normal checkout), while `regime`, `hysteresis` and
`counterfactual` each carry their own `status`/`note` because each reads a different, currently
-empty-or-absent journal. `empty` there means the journal was opened and holds nothing yet
("no regime labels yet — the engine has not been run on recorded data" /
"no counterfactual journal yet"); `unavailable` means it could not be read or verified, reported
by **exception type only, never the path** (stricter than rule 6 requires for this file, by
instruction). The whole snapshot is `unavailable` only when RULES.md itself cannot be read or
§5's numbers cannot be parsed from its own text, and `empty` only when RULES.md is readable but
its §5 table has no rows.

**The hysteresis section is a stated assumption, not a live read.** Nothing in the repo persists
the allocator's actual current positioning or the date of its last structural rotation — that is
runtime state a live deployment would hold, and none exists yet. `eligible_for_tilt` is computed
from a cold start (`current_regime=None, last_rotation_on=None`), so it answers "has the latest
label persisted long enough on its own to justify an initial tilt", never "would a live
deployment rotate right now"; the rotation-cap half of the gate cannot be evaluated without that
missing state. `earliest_persistence_met_date` is a calendar-day estimate assuming the current
streak continues uninterrupted — not a trading-calendar-exact date.

### `trials.json`
`data`: `{"global_n": int, "by_scope": [{"family", "district", "n"}], "counter_of_record": "MLflow"}`
`status: "unavailable"` when no Supabase mirror/credentials — **never write
`global_n: 0` in that case**, because "we could not look" must not render as
"no experiments have run".

## Site consumption rules

- The site fetches these files **relative to itself** (`./data/<name>.json`),
  nothing else, ever — no other host, no CDN, no analytics.
- The site must render completely and honestly when **every** file is
  `status: "empty"` — that is the state it first ships in and the acceptance
  bar for Track CA.
- A file with `status: "unavailable"` renders a distinct visual state
  (not-configured / could-not-read) that can never be mistaken for "all
  clear" or for "nothing has happened yet".
- Every page shows the snapshot age from `meta.json` and turns it amber past
  24h, red past 72h. A stale green is worse than no green.
