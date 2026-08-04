---
title: Parallel Claude Code session tracks
date: 2026-08-04
status: active
related: [D-048, D-037, D-046]
---

# Parallel session tracks (D-048)

The user runs multiple Claude Code sessions at once to use spare Max-plan
capacity. Phases are sequential by design, so parallelism comes from
**decoupled tracks**, not phase-per-session. Rules that make this safe:

1. **One track = one session = one branch = one directory.** A session never
   edits outside its charter directory.
2. **Only the integrator session** (the long-running main session) edits
   PROGRESS.md, DECISIONS.md, SPEC.md, RULES.md, CLAUDE.md, or anything in
   `cornucopia/recorder/`, `cornucopia/kalshi/`, `cornucopia/qc/`,
   `cornucopia/trials.py`. Worker sessions REPORT decisions and progress in
   their final message; the integrator records them.
3. **Workers open PRs but never merge.** The integrator reviews and merges
   under D-037. Protected main + the lookahead gate serialize everything.
4. Worker branches: `claude/track-<name>`. Rebase on main at session start.

## Track A — Options Lab (Phase 8 pull-forward)

Fully decoupled: pure math, no data dependencies, validated against QuantLib.

Paste to start the session:

> Read CLAUDE.md, SPEC §14 (Options Lab) and docs/parallel-tracks.md Track A.
> You are a WORKER session: own ONLY the new top-level `options_lab/` package
> and branch `claude/track-options-lab`; never edit PROGRESS/DECISIONS/SPEC/
> RULES/CLAUDE.md or cornucopia/. Build Black-Scholes, CRR binomial, and
> Monte Carlo pricers with greeks, unit-tested against a QuantLib validation
> grid (QuantLib as a dev-only dependency in a new requirements-optionslab.txt,
> NOT in requirements-core). Acceptance: SPEC §18 Phase 8 pricer criterion.
> Open a PR when green and end with a report: what was built, test counts,
> any decisions needing a DECISIONS entry.

## Track B — D2 Cornucopia: EDGAR loaders + D-007 analysis

Decoupled from D1 recording. Touches `cornucopia/edgar/` only — the lookahead
gate applies (two-timestamp rule: known_ts = filing timestamp).

Paste to start the session:

> Read CLAUDE.md, SPEC §5 (Cornucopia, D2 lines) and docs/parallel-tracks.md
> Track B. You are a WORKER session: own ONLY `cornucopia/edgar/` (new),
> `tests/cornucopia/test_edgar*.py`, and branch `claude/track-d2-edgar`;
> never edit PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md or other cornucopia
> packages. Deliverables: (1) EDGAR fundamentals via edgartools keyed to
> FILING timestamps (known_ts = filing time, never fiscal period end;
> pandera schema in your own module registered without touching the recorder
> registry — export it for later integration), lazy-imported heavy deps per
> D-031; (2) a docs-style analysis of survivorship-free daily equity data
> sources for D-007 (candidates, cost, delisted coverage, recommendation) as
> `docs/D-007-equity-data-analysis.md` — analysis only, the user decides.
> Open a PR when green and end with a report as above.

## Track C — integrator (this session)

Arena backtester core against synthetic data (Phase 2 pull-forward), plus
review/merge of worker PRs, PROGRESS/DECISIONS upkeep, and the home-node
recording pipeline. The data clock stays this session's first priority.
