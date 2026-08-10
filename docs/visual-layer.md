---
title: "The visual layer — current state, options, and where operator ideas land"
date: 2026-08-09
type: design-notes
status: collecting-ideas
related: [D-116, SPEC §15]
---

# The visual layer

*Started 2026-08-09 when the operator asked "when can we start on a visual
layer?" Answer: now — this document is where the ideas go, and it becomes the
charter source for visual-layer work tracks.*

## What exists today

**Mission Control** (`mission_control/`, SPEC §15) — a read-only Streamlit app,
already merged and tested, with eight pages: system map, Arena leaderboard,
tribute detail, Cryochamber, Graveyard, Chronicle view, Bursar ledger, and the
Village audit trail. It renders honestly against empty data today and fills
itself as verdicts/records accumulate. Run it on the home node:

```
cd ~/Commonwealth && pip install -r requirements-missioncontrol.txt && python -m streamlit run mission_control/app.py
```

Expected: a browser tab opens at `localhost:8501` with the page list in the
sidebar (mostly empty states until the first verdict lands — by design).

Also merged and waiting for a consumer: the **dynamic-vs-static
counterfactual series** (`allocator/counterfactual.py`, Track BB) emits
JSON-ready rows specifically shaped for a Mission Control chart, and the
Bench emits daily paper-P&L records.

## The fork in the road (decide after the ideas list exists)

1. **Extend Streamlit MC** — fastest, pure Python, zero new infra; right for
   operational dashboards (QC status, clock, leaderboards, ledgers). Limits:
   layout control, animation, custom rendering.
2. **A proper web app** (static or lightly-served JS; charts on canvas/SVG) —
   the high-ceiling path for anything expressive: the tournament as a
   *spectacle* (bracket views, tribute "cards", kill-list wall, live regime
   dial), publication-quality figures for the paper, phone-friendly views.
   This is where `@chenglou/pretext` (operator-supplied, 2026-08-09 — pure-JS
   text measurement/layout, no DOM reflow) belongs: it enables precise
   canvas-rendered text layouts (virtualized tables, dense annotated charts)
   without fighting the browser. Not installable anywhere yet — it becomes a
   dependency the day this path starts.
3. **One-off artifacts** — for single analyses (e.g. the AY optimism study as
   a visual explainer), rendered pages beat apps; no infra at all.

Read-only is non-negotiable on every path (D-030): the visual layer observes
the machine, it never steers it.

## Operator ideas (append here)

*(empty — operator to dump the list; each idea gets: what it shows, who looks
at it and when, and which data source feeds it. The integrator then sorts
them into the fork above and charters tracks.)*
