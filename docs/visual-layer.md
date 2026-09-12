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
   the browser**. *Two stated exceptions, dated: the Quantbot's same-origin proxy path
   (D-131) and read-only connections to the venues' PUBLIC price feeds for live scoreboard
   marks (D-136) — data in, never a key out.* Read-only becomes *physical* — a site with no database
   client cannot write, which is a strictly stronger posture than D-030's
   source-scan guard (which the exporter still gets, cloned from
   `tests/mission_control/test_readonly_guard.py`).
   *Dated exception, 2026-09-06 (D-131):* the **Quantbot** is the visual
   layer's one server-side component — the static site is served behind a
   same-host reverse proxy that forwards exactly one same-origin path
   (`/quantbot/`) to the Hermes API server and injects the key itself. The
   browser still holds no credential and still fetches only its own origin;
   the backend is read-only by mandate (`docs/steward-mandate.md`), Tailnet-
   only, and its absence renders as an honest "unavailable" state. Nothing
   else in this rule changes.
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

**Streamlit Mission Control is scheduled for DELETION** (operator instruction,
2026-08-10, after viewing it: "let's delete it though because we're creating
the true platform" — D-119). Sequencing so nothing breaks: Track CA **copies**
the reader layer (`mission_control/data.py` + `local_sources.py` logic) into
`capitol/export/` — capitol must NOT import from `mission_control` — and once
CA merges, the integrator deletes `mission_control/`, `tests/mission_control/`
and `requirements-missioncontrol.txt` in one reviewed commit (with the SPEC
§15 changelog note that the Capitol is §15's implementation). Until that
commit lands, MC still runs but receives zero effort.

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

**Tournament wing** (the Games, staged from the ledger): **the Arena Map**
(the landing page — see "The Arena Map" below),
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

## Running it (operator)

Both halves are merged. One block on the **Mac** builds the snapshots and
serves the site; it needs no credentials and no network, and the pages that
have real content today (the calibration decision trail, the fill-sim
explainer, the safeguard board, the tribute roster) will fill in immediately
while the verdict-lit views show their designed "awaits" states.

```
cd ~/Commonwealth && (lsof -ti tcp:8765 | xargs kill 2>/dev/null; true) && git pull --ff-only && source .venv/bin/activate && python -m capitol.export --out capitol/site/data && cd capitol/site && python3 -m http.server 8765
```

Then open `http://localhost:8765/` — the Arena Map is the landing page.
Ctrl+C stops the server. If the `source` line fails with "no such file", run
`python3 -m venv .venv` once and repeat the block.

Phone access over Tailscale and a real add-to-home-screen manifest arrive in
a later round; today this is a desktop page that happens to be responsive.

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

## The Arena Map (landing page — from operator idea #1)

The operator supplied a visual reference (2026-08-10): a dark radial
"constellation" map — a colorful particle burst at center, seven serif-labeled
sector anchors arranged in a ring, each anchor sprouting a branching
constellation of small dots, some filled and some hollow, with tiny accent-
colored nodes near each anchor. Adopted as the Capitol's landing page,
translated to this project:

- **Center: the Cornucopia** — literally the center of the arena in the
  source material, and literally the data source here. The particle burst is
  the recorded feeds (one mote per feed/day of clean data; the 72h clock and
  QC verdict live at the core).
- **The ring: the organs as constellations** — Arena, Gauntlet, Bench,
  Cryochamber, Graveyard, Victors' Village, Observatory, Ledger, each with a
  serif label + plain-language sublabel (e.g. GAUNTLET · "eight gates, one
  verdict"), each **clickable into its wing/page** — the map is the
  navigation, not decoration.
- **Dot semantics = honest-empty made visual** (the reference's filled vs
  hollow dots, adopted as a rule): **hollow** = a record slot that does not
  exist yet (with its lighting milestone in the hover/caption), **filled** =
  a real record exists, **accent-colored** = activity in the last 24h. The
  Graveyard constellation grows a dot per death; the Gauntlet shows eight
  dots per judged tribute (one per gate, colored by PASS/FAIL); the
  Cornucopia burst thickens with every clean recording day. On day one the
  map is mostly hollow — and states plainly what lights each branch, so an
  empty machine reads as "a season about to start", never as broken.
- Pure inline SVG (no libraries); layout is a fixed radial template computed
  from the snapshot files; phone renders the same map scaled (D-045).

## Operator ideas

*(standing section — paste ideas here or in chat; each gets sorted into a
wing and a round.)*

1. **2026-08-10 — radial constellation map as the high-level platform view,
   click-through to deeper layers** (visual reference supplied) → adopted as
   the landing page, spec above; ships in Track CA (round 13). Operator has
   more ideas to share later.
2. **2026-09-06 — "structuring lite" (from the operator's GS Visual Structuring link,
   D-129):** an Options Lab wing view that draws payoff diagrams, greeks and the fitted vol
   surface for any structure the Lab can price (BS/CRR/MC pricers already validated vs QuantLib,
   D-054), with the friction-vs-edge verdict ("edge smaller than friction at my size") rendered
   as the headline number. Phase 8; every number carries its error bar per the §15 design rules.
3. **2026-09-06 — "the Obsidian graph": the whole project as an explorable link graph** (the
   operator's second visual reference: Obsidian's graph view — nodes for every record, hover-lit
   neighbours, drag, groups). Assessed and designed in `docs/atlas.md`: Obsidian itself cannot be
   the visual layer (desktop app, random physics, no provenance, no Tailnet phone path), but an
   Obsidian-style **Atlas** view inside the Capitol can, built from the repo's own metadata (a
   2026-09-06 extraction found 191 nodes / 456 edges with no new authoring), deterministic and
   read-only per the rules above. Prototype published for the operator's judgment; charter as
   Round 14 Track CC on confirmation.
