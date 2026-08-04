---
title: Parallel Claude Code session tracks
date: 2026-08-04
status: active
related: [D-048, D-050, D-037, D-046]
---

# Parallel session tracks (D-048, extended D-050)

The user runs multiple Claude Code sessions at once to use spare Max-plan
capacity. Phases are sequential by design, so parallelism comes from
**decoupled tracks**, not phase-per-session.

## Rules that make this safe

1. **One track = one session = one branch = one directory.** A session never
   edits outside its charter directory.
2. **Only the integrator session** edits PROGRESS.md, DECISIONS.md, SPEC.md,
   RULES.md, CLAUDE.md, or `cornucopia/recorder|kalshi|qc`, `cornucopia/trials.py`.
3. **Workers open PRs but never merge**, and put their final report **in the PR
   body** (see the charter's last line). The integrator reads PR bodies through
   the GitHub MCP — the user never pastes worker output.
4. Worker branches: `claude/track-<name>`. Rebase on main at session start.
5. Protected main + the lookahead gate serialize everything; conflicts are
   structurally impossible while rule 1 holds.
6. **Workers never block on the user.** The charters are designed to be
   one-shot: on an ambiguous architectural choice, the worker takes the most
   conservative option, proceeds, and flags it in the PR body for the
   integrator to turn into a DECISIONS entry. The user's only jobs are
   launching the session and approving tool permissions.

## How the integrator manages the fleet

Per worker PR, the integrator: reads the PR body report + diff via MCP → runs
the suite → merges under D-037 → writes the DECISIONS/PROGRESS entries the
worker was forbidden from writing. Cost per PR is small (read + merge + record),
which is what makes a fleet viable. **The bottleneck is integrator review, not
worker capacity** — 3–4 concurrent workers is the practical ceiling before PRs
queue behind each other.

## Model / effort tiering (D-050)

The rule: **verifiability sets the tier.** Where a mechanical oracle exists
(QuantLib reference grid, synthetic cases with known closed-form answers,
pandera schemas, the lookahead gate), a cheaper model is safe — a wrong answer
fails a test rather than reaching main. Where the work *defines* methodology or
invariants, no oracle exists downstream, so it gets the frontier model. This is
CLAUDE.md's tiering applied per track.

| Track | Model | Effort | Why |
|---|---|---|---|
| A Options Lab | Sonnet | medium | QuantLib grid is an exact oracle |
| B D2 EDGAR | Sonnet | medium | pandera + lookahead gate catch leakage |
| D Gamemakers | **frontier** | high | Defines the statistics the whole project rests on (D-010); a subtly wrong DSR passes tests and corrupts every verdict |
| E Tooling | Haiku/Sonnet | low | Fully specified by SPEC §7; linting is mechanical |

Spend the week's frontier credits on **D**. Everything else is Sonnet or below.

---

## Track A — Options Lab (Phase 8 pull-forward)

> First run: `git checkout -b claude/track-options-lab`. Never commit or push to main.
>
> Read CLAUDE.md, SPEC §14 (Options Lab) and docs/parallel-tracks.md Track A.
> You are a WORKER session: own ONLY the new top-level `options_lab/` package
> and branch `claude/track-options-lab`; never edit PROGRESS/DECISIONS/SPEC/
> RULES/CLAUDE.md or cornucopia/. Build Black-Scholes, CRR binomial, and
> Monte Carlo pricers with greeks, unit-tested against a QuantLib validation
> grid (QuantLib as a dev-only dependency in a new requirements-optionslab.txt,
> NOT in requirements-core). Acceptance: SPEC §18 Phase 8 pricer criterion.
> Open a PR when green; put your full report IN THE PR BODY — what was built,
> test counts, and any choice that needs a DECISIONS entry.

## Track B — D2 Cornucopia: EDGAR loaders + D-007 analysis

> First run: `git checkout -b claude/track-d2-edgar`. Never commit or push to main.
>
> Read CLAUDE.md, SPEC §5 (Cornucopia, D2 lines) and docs/parallel-tracks.md
> Track B. You are a WORKER session: own ONLY `cornucopia/edgar/` (new),
> `tests/cornucopia/test_edgar*.py`, and branch `claude/track-d2-edgar`;
> never edit PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md or other cornucopia
> packages. Deliverables: (1) EDGAR fundamentals via edgartools keyed to
> FILING timestamps (known_ts = filing time, never fiscal period end; pandera
> schema in your own module, exported for later integration — do not touch the
> recorder registry), heavy deps lazy-imported per D-031; (2)
> `docs/D-007-equity-data-analysis.md` — survivorship-free daily equity data
> sources (candidates, cost, delisted coverage, recommendation). Analysis only;
> the user decides. Open a PR when green; full report IN THE PR BODY.

## Track D — Gamemaker statistics (Phase 4 pull-forward)

The highest-value decoupled track: pure statistics, no data dependency, and
SPEC calls the Gamemaker the star of the project.

> First run: `git checkout -b claude/track-gamemaker`. Never commit or push to main.
>
> Read CLAUDE.md, SPEC §8 (Gamemakers), RULES.md §2, DECISIONS D-003/D-010, and
> docs/parallel-tracks.md Track D. You are a WORKER session: own ONLY the new
> top-level `gamemaker/` package, `tests/gamemaker/`, and branch
> `claude/track-gamemaker`; never edit PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md
> or cornucopia/. Implement from AFML ourselves (D-010 forbids importing these):
> (1) purged K-fold CV with embargo, (2) Deflated Sharpe Ratio taking N from the
> trial counter — read it via `cornucopia.trials.TrialRegistry.trial_count`, do
> not reimplement counting, (3) PBO via CSCV, (4) the parameter-plateau check
> from RULES §2. Every statistic needs unit tests against SYNTHETIC cases with
> known answers (CLAUDE.md): pure-noise strategies must deflate to ~0 DSR, a
> planted-overfit set must show PBO > 0.5, purging must provably remove leaked
> neighbours. Do not touch live data. Open a PR when green; full report IN THE
> PR BODY, flagging every methodology choice for a DECISIONS entry.

## Track E — Tooling: manifest linter + synthetic market data

Cheap, well-specified, good for a low-cost model; unblocks Phase 3 intake.

> First run: `git checkout -b claude/track-tooling`. Never commit or push to main.
>
> Read CLAUDE.md, SPEC §7 (tribute manifest schema) and docs/parallel-tracks.md
> Track E. You are a WORKER session: own ONLY `tools/lint_manifests.py`,
> `tools/synth_market_data.py`, their tests, and branch `claude/track-tooling`;
> never edit PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md or cornucopia/.
> (1) A manifest linter validating tribute markdown+YAML frontmatter against
> SPEC §7 — required fields, enum membership, mechanism paragraph present and
> non-trivial (no mechanism = rejected at intake, a hard CLAUDE.md invariant),
> kill_criteria pre-committed; exit-code contract and OK/XX output style copied
> from tools/check_venue_access.py. (2) A synthetic L2/trade generator emitting
> frames valid against `cornucopia.recorder.schemas` (import the registry, do
> not redefine it), with controllable gaps and a planted-leak mode — the Arena
> and lookahead suites need a data source that does not depend on recording.
> Open a PR when green; full report IN THE PR BODY.

## Track C — integrator (the long-running session)

Arena backtester core against Track E's synthetic data (Phase 2), review/merge
of every worker PR, DECISIONS/PROGRESS upkeep, and the home-node recording
pipeline. **The data clock stays this session's first priority.**
