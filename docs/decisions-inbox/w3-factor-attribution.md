**D-xxx · 2026-09-15 · Wire SPEC §11 factor attribution into the funnel and Capitol as a post-verdict report, never a verdict input (D-010).**

Context: `factors/` (model.py, exposures.py, covariance.py, attribution.py, timeseries.py) existed
complete and tested, but nothing in `funnel/` called it — `grep -rn "from factors" funnel/` was
empty. Phase 7 acceptance is "factor attribution on every judged tribute" (SPEC §11, §18), and
D-010 pre-registers the constraint that attribution is a report and can never feed back into the
verdict.

Options considered:
1. **Run attribution inside `gamemaker.gauntlet` or fold it into `run_gauntlet`'s return value.**
   Rejected outright — `gamemaker/` is reserved for this track and, more to the point, giving the
   Gamemaker package any awareness of a report that exists purely to describe its own output
   inverts the dependency D-010 requires: attribution reads the verdict, the verdict must never
   read attribution.
2. **Add a new `ATTRIBUTION` stage to `funnel.stages.StageName`/`STAGE_ORDER`.** Rejected. A new
   stage would need its own PASS/FAIL/BLOCKED semantics and would appear in every stage-order
   assertion across the test suite (`tests/funnel/test_rehearsal_walk.py` pins
   `STAGE_ORDER` exactly). Since attribution can never gate anything, giving it stage status would
   overstate what it is.
3. **File the attribution artifact under the existing GAUNTLET stage, called from
   `TributeFunnel.run()` strictly after `_stage_gauntlet` returns a `Verdict`, with the whole call
   wrapped so no exception can reach `run()`.** Chosen. `funnel/attribution.py` is a new,
   self-contained module; the only touch to the pipeline itself is one call inside
   `TributeFunnel.run()` (`funnel/runner.py`, not reserved) that appends an `"attribution"`
   `Artifact` and extends the GAUNTLET `StageResult.artifact_keys` tuple by one entry — the
   stage's `outcome`/`summary`/`detail`, and the `Verdict`/`Disposition` computed before it runs,
   are never touched. Pinned by
   `tests/funnel/test_attribution_never_touches_verdict.py`: `funnel.stages.STAGE_ORDER` is
   asserted unchanged, and an injected attribution failure (`funnel.runner.run_after_verdict`
   monkeypatched to raise) is shown to leave the verdict, disposition and the gauntlet's own
   recorded stage result byte-identical to a clean run — the one difference is the presence or
   absence of the `attribution` artifact itself.

Reasoning for the reuse boundary: `funnel.attribution.attribute_tribute_returns` never
recomputes the tribute's own return series — it takes the SAME per-period array
`gamemaker.gauntlet.SweepOutput.selected_returns` already produced. That array had no index of
its own (`SweepOutput.returns_matrix` is a bare ndarray by design — the Gamemakers never need row
timestamps), so a new optional field `SweepOutcome.returns_index` was added in `funnel/sweeps.py`
(additive, defaults to `None`, populated from the sweep's own `DataFrame.index` in both
`ArenaSweepRunner` and `MatrixSweepRunner`) purely so a report-only consumer downstream could
recover the timestamps without re-deriving a clock. This is the one place this track touched a
data structure rather than only adding new code.

The factor-return panel itself (the K-factor series attribution regresses the tribute's returns
against) is new computation — nothing built it before. It is assembled from whatever
`price/volume/funding` frames the sweep already read (`TributeFunnel.sweep_runner.frames`,
reshaped by `funnel.attribution.district1_exposure_inputs` into the per-asset PIT frames
`factors.exposures` expects), at evaluation periods equal to the tribute's own return series
timestamps (floored to an hourly `return_freq`), using the *most recent completed bucket* as each
period's realized return. That periodization is this track's own choice, not `factors/`'s —
flagged per `docs/parallel-tracks.md`'s "ambiguous architectural choice -> most conservative
option, flag in the PR body" convention, same as `factors/exposures.py`'s own module docstring
already flags its market-composite construction.

**A structural finding, not a bug, worth recording because it determines what `factors.json` will
show on live D1 data for some time: `factors.model.estimate_period_factor_returns` drops a row
(an asset) the moment ANY of its factor exposures is NaN, not just the NaN factor.** D1 today
records no funding channel (`factors.exposures.carry_exposure`'s own documented NaN case, pending
the Kraken Derivatives US connector), so CARRY is NaN for every asset in every period, which
means every period's cross-sectional regression currently has zero assets left after the NaN
drop, and `estimate_factor_return_panel` raises `InsufficientDataError` before it ever reaches the
"D1 has 3 assets vs. 4 factors" limit the package's own docstring already documents. Both facts
compound: even once D1's universe grows past four assets, attribution will not produce a live
result until either funding is recorded or the model is changed to drop the affected FACTOR
column instead of the affected ASSET row when a column is globally absent. Neither change is
made here — `factors/model.py` is untouched, D1's own honest-empty state is that attribution
reports `ran: false` with this reason, and `funnel/attribution.py`'s module docstring and this
track's test fixtures (`tests/funnel/test_attribution.py`) both supply their own synthetic
`funding` series specifically so the success path is exercised at all. Flagged for whoever owns
`factors/` next, not fixed here.

**Wiring into Supabase.** `funnel.attribution.AttributionOutcome` is packaged into
`public.verdicts.stats.attribution` at file time (`TributeFunnel._file`, `funnel/store.py`
untouched — `stats` is already a free-form JSONB column, so no migration was needed). This is the
same kind of extraction `dsr`/`pbo` already get out of the verdict for storage, done after
everything is decided, and is why it does not conflict with D-010. `capitol/export/snapshots.py`'s
new `build_factors` reads the same `public.verdicts` rows `build_verdicts` already reads
(an independent read — no builder in this module shares a fetch, by existing convention) and
projects `stats.attribution` per row; a verdict row with no `attribution` key (funnel halted
before the sweep, or predates this track) is silently absent from `factors.json` rather than
backfilled. `capitol/CONTRACT.md` bumped to v1.5 with a `factors.json` (v1.0) entry;
`capitol/export/schemas/factors.schema.json` added; `SNAPSHOT_NAMES` extended in
`capitol/export/runner.py` and mirrored in `tests/capitol_site/conftest.py`;
`capitol/site/js/boot.js`'s `SNAPSHOTS` and `PAGE_NEEDS.tributes` extended; the three
`tests/capitol_site/fixtures/*` worlds regenerated via `_generate.py` (factors reads `unavailable`
in the unavailable world, `empty` — "no tribute has been judged yet" — in the empty and populated
worlds, matching `verdicts.json`'s own story in each). Per-tribute factor bars (alpha, an R² bar
reusing the existing `.bar`/`.bar-fill` CSS already used by the fill-sim page, the largest
|loading| exposure, and a repackaged-beta chip) were added to `capitol/site/js/viewmodel.js`
(`factors()`) and `render.js` (`factorAttributionHtml`, wired into `tributeCard`/
`tributesSection`), with two new `capitol/site/js/rules.js` glossary entries
("factor attribution", "repackaged beta").

Tests: `tests/funnel/test_attribution.py` (unit tests on the funnel-side module — the bookkeeping
identity from `factors.attribution` holds through the funnel's own wiring, `district1_exposure_inputs`
reshapes without inventing, `run_after_verdict` never raises), `tests/funnel/
test_attribution_never_touches_verdict.py` (the pin this track's brief asked for),
`tests/capitol/test_factors_snapshot.py` (the builder's honest-empty/unavailable/live shapes,
schema-checked), `tests/capitol_site/test_factors_render.py` (the shipped JS, run under node,
proving the honest-empty wording, a live render, a `ran: false` render and the unavailable case
all read distinctly on the actual page). `python tools/capitol_layout_audit.py` reports 0
findings across all three worlds; `python -m pytest tests/lookahead -q` stays green (this track
never touched `cornucopia/`).

Status: FINAL for this track's scope. Open for the integrator: assign the D-number; the
`factors/model.py` NaN-column finding above may warrant its own follow-up entry once someone
picks it up.
