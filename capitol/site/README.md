# `capitol/site/` — the Capitol, a zero-build static site

Vanilla HTML, CSS and JavaScript with inline SVG. **No bundler, no framework,
no CDN, no web font, no analytics, no credentials, and no network request to
any host at all** — the only fetches this site makes are
`./data/<name>.json`, relative to itself. `tests/capitol_site/test_static_hygiene.py`
fails the build if that ever stops being true.

It is read-only by construction. There is no database client here, so there is
nothing to write with: a strictly stronger posture than a source-scan guard.

## Serve it

One block, run on the home node from the repo root. It links the exporter's
output into place and starts a local server on port 8765:

```
ln -sfn "$(git rev-parse --show-toplevel)/data/capitol" "$(git rev-parse --show-toplevel)/capitol/site/data" && cd "$(git rev-parse --show-toplevel)/capitol/site" && python3 -m http.server 8765
```

Expected: `Serving HTTP on :: port 8765 ...`, then open
<http://localhost:8765/>. If `data/capitol/` does not exist yet, the `ln` line
still succeeds and every panel renders its **could-not-read** state — which is
the correct, honest reading of "the exporter has not run".

Stop with Ctrl-C.

## What is here

| file | what it is |
|---|---|
| `index.html` | the **Arena Map** (the landing page) plus the cockpit strip |
| `tributes.html` | one dossier per tribute — mechanism verbatim, kill criteria, holdout |
| `calibration.html` | the calibration decision trail: guess → measured → applied |
| `fillsim.html` | the fill-simulator honesty study, made visceral |
| `safeguards.html` | suites and the red-team findings register |
| `gauntlet.html`, `killwall.html` | honest empty frames, each naming the milestone that lights it |
| `glossary.html` | every term of art in one clause |
| `js/rules.js` | **presentation rules as data** — the single copy, shared with the tests |
| `js/viewmodel.js` | pure snapshot → view-model functions (no DOM, no clock, no fetch) |
| `js/arenamap.js` | deterministic radial layout + inline SVG for the map |
| `js/render.js` | pure view-model → HTML-string renderers |
| `js/boot.js` | the only file that touches the document or the network |
| `css/capitol.css` | the design system; dark-first as a committed choice |
| `data/` | mount point for the exporter's snapshots (never committed) |

## The rules the code enforces

* **Snapshot age on every page.** Amber past 24h, red past 72h, and RED — not
  silence — when the age cannot be determined at all. A stale green is worse
  than no green.
* **`empty` and `unavailable` are never the same picture.** `empty` (the source
  works and truthfully holds nothing yet) is a quiet dashed panel naming the
  milestone that will fill it. `unavailable` (we could not look) is a hatched,
  dotted, violet panel that states the reason and says in words that it is not
  an all-clear.
* **No number is ever invented.** A missing value renders `—`. In particular
  the sacred N renders `—`, never `0`, when the trial counter could not be
  read: "we could not look" must not read as "no experiments have run".
* **Plain language beside every term of art.** DSR, PBO, purged CV, holdout,
  optimism, clean sample — each carries its one-clause explanation where it
  appears, and all of them live on `glossary.html`.
* **Failure isolation.** Every panel renders inside its own guard, so one
  unreadable snapshot blanks one panel and never the page.
* **Determinism.** The Arena Map's geometry is a pure function of
  `arena_map.json` — hash-seeded, never `Math.random`, never the clock. The
  same snapshot always draws the same constellation.

## Reading the map

The burst at the centre is the **Cornucopia**: one mote per clean recording
day-feed. The ring is the platform's organs, each a link into its own page.
Dot semantics are the honesty rule made visual:

* **filled** — a real record exists;
* **hollow** — a record slot that does not exist yet (its milestone is in the
  hover title and in the list beneath the map);
* **accent** — touched in the last 24 hours.

On day one almost everything is hollow. That is the point: the map should read
as *a season about to start*, and every unlit constellation says in words what
will light it.

## Phones

The layout is fluid (`viewBox` SVG, auto-fit grids, scrollable tables) and the
map has a full text twin — the zone list under it carries the same facts and is
keyboard- and screen-reader-navigable. The PWA manifest and the Tailscale pass
are a later round; nothing here is desktop-only.
