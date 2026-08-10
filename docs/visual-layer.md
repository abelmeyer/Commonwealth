---
title: "The Capitol — the visual layer: decided plan"
date: 2026-08-10
type: design-plan
status: adopted
related: [D-116, D-118, SPEC §15, D-030, D-045, D-046]
supersedes: "the 2026-08-09 idea-collection stub (this file's own first version)"
---

# The Capitol — the visual layer

*Decided 2026-08-10 with the operator (D-118). Named for the city that watches
the Games. One web application, three wings, replacing Streamlit Mission
Control over time. This document is the plan of record; Round 13+ charters in
`docs/parallel-tracks.md` implement it.*

## Plain-English summary

The operator chose: **one proper web app** — not a Streamlit extension, not a
split system — serving all three jobs at once: the **morning cockpit** (is the
machine healthy, what needs me today), the **tournament stage** (tribute
cards, the gauntlet walk, the kill wall — the project made unforgettable),
and the **evidence exhibit** (the audit trail a skeptical quant could walk).
It runs from a folder on the Mac today, reaches the phone via Tailscale next,
and the day the repo goes public it hosts free on GitHub Pages as the
portfolio artifact — same site, real season data.

## Architecture (the part everything else hangs on)

Three design-exploration agents examined this independently and converged;
the operator's platform choice confirms it:

1. **A snapshot exporter, in Python** (`capitol/export/`): reuses the same
   readers Mission Control already trusts (`mission_control/data.py` +
   `local_sources`) and writes **provenance-stamped JSON snapshots** to
   `data/capitol/` — every file carries git SHA, build time, and source. The
   exporter is also how the currently *unpersisted* series (dynamic-vs-static
   race, allocation stage trail, regime readings, QC verdicts as data) get a
   durable record at all — the visual layer forces the record layer the paper
   needs anyway.
2. **A zero-build static site** (`capitol/site/`): vanilla HTML/CSS/JS,
   inline SVG/canvas, **no CDNs, no bundler, no backend, no credentials in
   the browser**. Read-only becomes *physical* — a site with no database
   client cannot write, which is a strictly stronger posture than D-030's
   source-scan guard (which the exporter still gets, cloned from
   `tests/mission_control/test_readonly_guard.py`).
3. **Serving**: `python -m http.server` on the Mac now → Tailscale serve +
   PWA manifest for the phone (the real D-045 Tier B) → GitHub Pages at
   write-up when the repo goes public. Zero infra cost at every stage
   (D-046).

Rules that hold on every page, forever:
- **Read-only forever** (D-030). No button that steers the machine will ever
  exist here.
- **Drama from real records only.** Empty states are designed ("the arena
  awaits", with the exact milestone that lights the view) — never fabricated
  content, never a placeholder number.
- **Every number carries provenance**: its producing record and its as-of
  age. A stale green is worse than no green — loud snapshot-age banners.
- **Plain language beside every term of art** (CLAUDE.md rule 8): DSR, PBO,
  purged CV each get their one-clause explanation where they appear.
- **One truth**: snapshots come from the same reshapers Streamlit reads; a
  golden drift-guard test asserts the two surfaces can never silently
  disagree while both exist.

**Streamlit Mission Control is frozen, not extended**: it keeps running as-is
until the Capitol covers its surface, then retires. No further worker effort
goes into it.

**pretext** (`@chenglou/pretext`, operator-supplied): vendored into
`capitol/site/vendor/` (MIT; no CDN) when the canvas-dense views land
(~round 3) — collision-free labels on the raw-vs-deflated dumbbell, dense
virtualized tables, annotated chart typography.

## The three wings and their views

**Cockpit wing** (landing page — answers "is everything OK and what needs me"):
heartbeat strip (nightly QC verdict + report age, 72h/continuity clock ring,
recorder liveness), kill-switch + gate-chain panel, spend + D-012 hardware-
gate meter, the sacred N masthead, and a decision queue in plain English with
an honest "Nothing needs you today".

**Tournament wing** (the Games, staged from the ledger): the Arena Gates
landing map (nine zones, each lighting as its organ produces records),
Tribute Cards (mechanism paragraph verbatim, kill criteria, status badge),
the Gauntlet Walk (eight gates lighting in order, verdict reveal), the Kill
Wall (cause-of-death plaques), the Cryochamber thaw watch (revival-predicate
gauges, capped at 0.99 while frozen), the Season Chronicle (every tribute's
status ribbon through time), Raw-vs-Deflated dumbbell (the thesis in one
picture, N printed huge), and The Race (SPEC §11's mandatory dynamic-vs-
static line, gap shaded — a null result renders proudly).

**Evidence wing** (the audit trail as exhibit — three views have real content
*today*): the calibration decision trail (guess → measured → applied /
withheld / rescinded, Amendments 4→5, live from `build_calibration_report()`),
the fill-sim honesty study as an interactive explainer (from the committed
AY report; gains a before/after panel when the recorder fix lands), the
safeguard status board (lookahead CI, red-team findings register, H2's row
flips green when the holdout guard merges), then verdict anatomy, the bench
evidence ledger, and data provenance (feed coverage matrix, gap Gantt,
Phase 0 acceptance evidence).

## Sequencing (worker rounds; charters in docs/parallel-tracks.md)

- **Round 13 — Track CA, the foundation** (one track, `capitol/` +
  `tests/capitol/` only): exporter + snapshot JSON schemas + read-only and
  drift guards + the static shell with the design system + **six views**:
  Arena Gates landing, cockpit heartbeat strip, Tribute Cards, calibration
  trail, fill-sim explainer, safeguard board (the last three alive with real
  content on day one) + honest-empty frames for the verdict views, each
  naming its lighting milestone + the operator serve block. Target: landed
  before the first verdict (~Aug 12+), so the first Gauntlet Walk reveal
  happens here.
- **Round 14** (2–3 parallel tracks, disjoint view files): Gauntlet Walk +
  verdict anatomy + dumbbell (lit by verdict #1); Kill Wall + Cryochamber +
  Season Chronicle (lit by first dispositions); QC/provenance + clock ring
  (lit now). Exporter-side: QC-as-JSON emission, counterfactual series
  persistence.
- **Round 15+**: The Race consumer, bench evidence ledger, PWA + Tailscale
  phone pass, pretext-powered dense figures, reviewer-mode walkthrough.
- **Write-up day**: scrub pass (no IPs/telemetry/keys — the snapshot dir is
  data, review it like data), GitHub Pages deploy of the season.

## Operator ideas

*(standing section — paste ideas here or in chat; each gets sorted into a
wing and a round. Nothing here yet — the operator's list is still owed.)*
