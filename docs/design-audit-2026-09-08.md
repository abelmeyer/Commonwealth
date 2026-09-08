---
title: "Design audit #1 — the Atlas prototype through the installed skills"
date: 2026-09-08
type: audit
status: done (v2.5 published)
related: [D-136, D-139, docs/design-prompts.md, docs/prototypes/atlas-v2.html, .claude/skills/THIRD_PARTY.md]
---

# Design audit #1 — the Atlas prototype (v2.4 → v2.5)

First use of the skills installed on 2026-09-08 (D-139). Method, as the skills prescribe: render the
artifact at the real viewports (desktop 1440×900, phone 390×844; closed and open states), measure
what can be measured, judge the visible result, cite a location for every finding, and separate
**quality defects** (fixed here) from **taste calls** (the operator's).

## Findings

| # | Skill | Observation (evidence) | Problem | Fix | Status |
|---|---|---|---|---|---|
| 1 | `critique-typography`, `better-accessibility` | Phone: node labels and subtitles rendered **6 px** tall, discs 12 px, dial 100 px — the SVG scaled the whole map to 390 px wide and the type with it | Unreadable and untappable on the device the operator will use most | Portrait viewBox; labels above (upper half) or below (lower half) each node; subtitles hidden on phone (the toast carries them on tap); SVG type enlarged so it lands at 13 px; discs 23 px; map hugs the top under the scoreboard | **fixed** — measured 13 px / 23 px / dial 135 px |
| 2 | `audit-ai-design-slop` (established UI failures: overlap), `critique-composition` | Desktop: breakdown panel grew to the viewport's right edge (1440 px) and collided with the open Quantbot box; phone: chat sheet and breakdown open together, text showing through | Two overlays fighting; clipped content | Panel width capped (max 380 px, right edge now 1240/1440); breakdown and Quantbot are mutually exclusive | **fixed** |
| 3 | `better-accessibility` (native elements first) | Scoreboard rows were `div role=button` with no `tabindex` and no key handler | Keyboard users could not open a row | Row head is a real `<button>` with `aria-expanded` and a focus ring; the "All transactions" button is its sibling, not its child | **fixed** — verified: focus + Enter opens the row |
| 4 | `better-accessibility` (hit areas, WCAG 2.5.8 floor 24 px) | Filter chips measured 36×21 px | Below the AA floor; far below 44 px on touch | 40×28 px desktop, 46×36 px phone | **fixed** |
| 5 | `critique-color` (contrast) | `--ink-faint #616d85` used for 10–11 px text ("NO RECORD", "active: 0", provenance lines) = **3.6:1** on the panel | Fails WCAG AA (4.5:1) for small text | New `--ink-faint-text #7d8aa2` (5.4:1) for text; `--ink-faint` kept for ticks and strokes | **fixed** |
| 6 | `audit-ai-design-slop` (typography clutter) | Top node's subtitle sat on the disc's dashed outline (zoomed crop) | Text over a stroke | Top label raised 12 units | **fixed** |
| 7 | `audit-ai-design-slop` (quality defect) | Quantbot example: eyebrow "EXAMPLE OF THE ANSWER FORMAT" ran straight into the sentence ("FORMATThe recorder's…") | Missing break | Eyebrow is a block | **fixed** |
| 8 | `no-ai-design-slop` (product truth), `better-writing` | Masthead still said "the profitability dial (click the number)" after the dial became money-in-the-system | Stale copy contradicting the design record (D-136) | Copy corrected; "click" → "tap … for its breakdown" | **fixed** |
| 9 | `critique-affordance` | "$0.00" opens the breakdown but nothing says so except the masthead | Hidden action | Small ▾ after "in the system" | **fixed** (a light touch; a design may do better) |
| 10 | `frontend-design`, `audit-ai-design-slop` (template chrome) | "All transactions **→**" | The arrow-suffix is the commonest generated-UI tell and carries no information | Removed | **fixed** |
| 11 | `review-animations`, `animate` | Needle: `transform .14s ease-out`, follows the pointer, reduced-motion respected. Toast: opacity .2 s. | Passes: under 300 ms, ease-out, purposeful | — | pass |
| 12 | `review-animations` (frequency), `audit-ai-design-slop` (motion theater) | Live nodes "breathe" (4.5 s infinite glow) | Non-user-triggered, repeats mechanically; its purpose (state = live) is real but a static glow says the same | **Taste call**: keep, or make the glow static and reserve motion for changes | operator |
| 13 | `critique-color` (semantic use) — and the Capitol's own rule "one meaning per tone" | The needle's **miss** colour `#a97ee0` is the Capitol's `--tone-unavailable` ("we could not look") | Purple now means two things | **Taste call**: change miss to the `empty` tone `#7f8da8` ("nothing there" — semantically exact), or keep purple for the needle and re-tone `unavailable` site-wide | operator (the operator asked for purple) |
| 14 | `frontend-design`, `audit-ai-design-slop` (template chrome) | Tracked ALL-CAPS labels on every destination and header; " · "-joined meta strings on scoreboard rows | Both are on the "generated look" lists | **Taste call**: the caps labels are the map's place names (one system, keep); the " · " strings could become a second line or chips in the real design | operator / Claude Design round |
| 15 | `critique-typography` | Headless Linux rendered "$0.00" with a fallback serif (odd decimal glyph); the Mac/iPhone stack (Iowan Old Style) was not present in the test browser | Verify on device, not a defect in the file | — | operator checks on phone |
| 16 | `critique-information-density` | Scoreboard footer is a six-line paragraph; masthead is a two-line sentence | Heavy for a panel and a header | Leave for the Claude Design round: one sentence + "how this board works" | later |

## Result

Prototype **v2.5** published at the same URL; nine fixes, two passes, three taste calls waiting on the
operator, two items deferred to the design round. Measurements after: phone labels 13 px, discs
23 px, dial 135 px; chips 28/36 px; breakdown right edge 1240/1440; rows keyboard-operable; no page
errors.
