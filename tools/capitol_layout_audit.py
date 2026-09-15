#!/usr/bin/env python3
"""The Capitol's layout screen (D-147): every page, many screens, three worlds.

Loads the static site in a real (headless Chromium) browser and fails on the
things a screenshot review keeps catching by eye:

* a JavaScript or console error on any page;
* sideways scroll, or an element wider than its container;
* text under 11px (D-140);
* duplicate element ids;
* on the Atlas: chrome that does not hug the screen edges (the scoreboard
  and wordmark at 40px on the desktop, the bar and pill on the phone), a
  door label that overlaps the scoreboard, the wordmark or the Quantbot, a
  label off the screen or away from its dot, and a dial that is not where
  the geometry says it is.

Every page is checked at the three canonical screens; the Atlas is checked
at every screen in VIEWPORTS, because its layout is computed, not flowed.
Each check runs in all three data worlds (populated, empty, unavailable) —
the empty and could-not-read states have their own markup and their own
ways to overflow.

Run it locally before any commit that touches capitol/site/:

    python tools/capitol_layout_audit.py            # verdict, exit 1 on findings
    python tools/capitol_layout_audit.py --shots out # also save screenshots

Needs `playwright` and a Chromium: `pip install playwright && python -m
playwright install chromium`. CI runs it as the `capitol-layout` job.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SITE = REPO / "capitol" / "site"
FIXTURES = REPO / "tests" / "capitol_site" / "fixtures"
WORLDS = ("populated", "empty", "unavailable")
PAGES = ["index", "ledger", "research", "data", "testing", "graveyard", "trading", "arenamap",
         "cockpit", "tributes", "calibration", "fillsim", "safeguards", "observatory", "gauntlet",
         "killwall", "glossary"]
# name, width, height. The first three are canonical and every page runs
# at them; the Atlas runs at all of them.
VIEWPORTS = [
    ("desk-canvas", 1440, 900),
    ("tablet", 1024, 768),
    ("phone-canvas", 390, 844),
    ("macbook-air", 1470, 800),
    ("fhd", 1920, 1080),
    ("hd", 1280, 720),
    ("desk-min", 1200, 700),
    ("phone-max", 1199, 700),
    ("ipad-portrait", 768, 1024),
    ("phone-large", 430, 932),
    ("phone-short", 390, 667),
    ("android", 360, 740),
    ("qhd", 2560, 1440),
]
CANONICAL = 3

PAGE_PROBE = """() => {
  const out = {overflow: [], tiny: [], dupIds: [],
               scrollW: document.documentElement.scrollWidth,
               clientW: document.documentElement.clientWidth};
  const seen = new Set();
  for (const el of document.querySelectorAll('#app *')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.closest('.atlas-legend, .sr-only')) continue;
    const fs = parseFloat(cs.fontSize);
    if (el.textContent.trim() && el.children.length === 0 && fs && fs < 10.9) {
      const k = el.className + '|' + fs;
      if (!seen.has(k)) { seen.add(k); out.tiny.push({cls: String(el.className).slice(0, 60), px: fs}); }
    }
    if (el.scrollWidth > el.clientWidth + 2 && cs.overflowX === 'visible' && cs.position !== 'absolute') {
      const k = 'o' + el.className;
      if (!seen.has(k)) { seen.add(k); out.overflow.push({cls: String(el.className).slice(0, 60), sw: el.scrollWidth, cw: el.clientWidth}); }
    }
  }
  const ids = {};
  for (const el of document.querySelectorAll('[id]')) { ids[el.id] = (ids[el.id] || 0) + 1; }
  out.dupIds = Object.keys(ids).filter(k => ids[k] > 1);
  return out;
}"""

ATLAS_PROBE = """() => {
  const vis = el => el && getComputedStyle(el).display !== 'none';
  const st = [...document.querySelectorAll('.atlas-stage')].find(vis);
  if (!st) return {missing: true};
  const r = el => { const b = el.getBoundingClientRect(); return {l: b.left, t: b.top, r: b.right, b: b.bottom}; };
  const vw = document.documentElement.clientWidth;
  const stageH = parseFloat(st.style.height);
  const out = {mode: st.id, k: parseFloat(st.dataset.k), cx: parseFloat(st.dataset.cx), cy: parseFloat(st.dataset.cy), stageH, vw};
  const sb = st.querySelector('.score') || st.querySelector('.sb-bar');
  const wm = st.querySelector('.wordmark') || st.querySelector('.ptop');
  const pill = st.querySelector('.qb-pill');
  const dial = st.querySelector('.dial');
  out.sb = r(sb); out.wm = r(wm); out.pill = r(pill); out.dial = r(dial);
  const stR = r(st);
  out.dialC = [(out.dial.l + out.dial.r) / 2 - stR.l, (out.dial.t + out.dial.b) / 2 - stR.t];
  const labs = [...st.querySelectorAll('.dest .lab')].map(l => ({name: l.querySelector('.name').textContent, ...r(l)}));
  const hit = (a, b) => !(a.r <= b.l || a.l >= b.r || a.b <= b.t || a.t >= b.b);
  out.overlapSb = labs.filter(l => hit(l, out.sb)).map(l => l.name);
  out.overlapWm = labs.filter(l => hit(l, out.wm)).map(l => l.name);
  out.overlapPill = labs.filter(l => hit(l, out.pill)).map(l => l.name);
  out.labOut = labs.filter(l => l.l < 0 || l.r > vw + 0.5 || l.t < 0).map(l => l.name);
  out.labFar = [...st.querySelectorAll('.dest')].filter(d => {
    const dot = r(d.querySelector('.dot')), lab = r(d.querySelector('.lab'));
    const dx = Math.abs((lab.l + lab.r) / 2 - (dot.l + dot.r) / 2), dy = Math.abs((lab.t + lab.b) / 2 - (dot.t + dot.b) / 2);
    return dx > (lab.r - lab.l) / 2 + 30 || dy > (lab.b - lab.t) / 2 + 40;
  }).map(d => d.dataset.label);
  return out;
}"""


def atlas_findings(a: dict, vw: int) -> list[str]:
    if a.get("missing"):
        return ["no visible Atlas stage"]
    desk = a["mode"] == "atlas-desk"
    sb, wm, pill, stage_h = a["sb"], a["wm"], a["pill"], a["stageH"]
    centre_x = (420 + vw) / 2 if desk else vw / 2
    k_lo, k_hi = (0.6, 1.25) if desk else (1.0, 1.6)
    # (measured, expected, tolerance, what) — the chrome's edge anchors
    anchors = [
        (sb["l"], 40 if desk else 12, 1.0, "scoreboard left edge"),
        (vw - pill["r"], 32 if desk else 16, 1.0, "Quantbot right gap"),
        (stage_h - pill["b"], 32 if desk else 24, 1.0, "Quantbot bottom gap"),
        (a["cx"], centre_x, 0.6, "orrery centre x"),
        (a["dialC"][0], a["cx"], 1.5, "dial centre x"),
        (a["dialC"][1], a["cy"], 1.5, "dial centre y"),
    ]
    if desk:
        anchors += [(sb["t"], 40, 1.0, "scoreboard top"), (vw - wm["r"], 40, 1.0, "wordmark right gap")]
    f = [f"{what} {got:.1f}px, expected {want:.1f}" for got, want, tol, what in anchors if abs(got - want) > tol]
    if not k_lo <= a["k"] <= k_hi:
        f.append(f"orrery scale {a['k']:.3f} outside [{k_lo}, {k_hi}]")
    overlaps = [
        (a["overlapSb"], "door label overlaps the scoreboard"),
        (a["overlapWm"], "door label overlaps the wordmark"),
        (a["overlapPill"], "door label overlaps the Quantbot"),
        (a["labOut"], "door label off the screen"),
        (a["labFar"], "door label away from its dot"),
    ]
    f += [f"{what}: {', '.join(names)}" for names, what in overlaps if names]
    return f


def page_findings(r: dict, errs: list[str]) -> list[str]:
    real = [e for e in errs if "404" not in e]
    found = [
        (r["scrollW"] > r["clientW"] + 1, f"sideways scroll {r['scrollW']}>{r['clientW']}"),
        (bool(r["overflow"]), "overflow " + json.dumps(r["overflow"][:3])),
        (bool(r["tiny"]), "text under 11px " + json.dumps(r["tiny"][:3])),
        (bool(r["dupIds"]), "duplicate ids " + json.dumps(r["dupIds"][:6])),
        (bool(real), "errors " + json.dumps(real[:2])),
    ]
    return [msg for hit, msg in found if hit]


async def run(worlds: tuple[str, ...], shots: Path | None, chromium: str | None) -> int:
    from playwright.async_api import async_playwright

    findings = 0
    checks = 0
    with tempfile.TemporaryDirectory(prefix="capitol-layout-") as tmp:
        async with async_playwright() as p:
            launch = {"executable_path": chromium} if chromium else {}
            browser = await p.chromium.launch(**launch)
            for wi, world in enumerate(worlds):
                site = Path(tmp) / world
                shutil.copytree(SITE, site, ignore=shutil.ignore_patterns("data"))
                shutil.copytree(FIXTURES / world, site / "data")
                port = 8795 + wi
                srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
                                       cwd=str(site), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    time.sleep(0.8)
                    for vi, (vname, w, h) in enumerate(VIEWPORTS):
                        pages = PAGES if vi < CANONICAL else ["index"]
                        ctx = await browser.new_context(viewport={"width": w, "height": h})
                        pg = await ctx.new_page()
                        for name in pages:
                            errs: list[str] = []
                            pg.on("pageerror", lambda e: errs.append("JS: " + str(e)))
                            pg.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
                            await pg.goto(f"http://127.0.0.1:{port}/{name}.html", wait_until="networkidle")
                            try:
                                await pg.wait_for_selector("body[data-ready]", timeout=8000)
                            except Exception:
                                print(f"FAIL {world:11s} {vname:13s} {name:12s} page never became ready")
                                findings += 1
                                continue
                            await pg.wait_for_timeout(250)
                            f = page_findings(await pg.evaluate(PAGE_PROBE), errs)
                            if name == "index":
                                f += atlas_findings(await pg.evaluate(ATLAS_PROBE), w)
                            checks += 1
                            if f:
                                findings += len(f)
                                for line in f:
                                    print(f"FAIL {world:11s} {vname:13s} {name:12s} {line}")
                            if shots:
                                shots.mkdir(parents=True, exist_ok=True)
                                await pg.screenshot(path=str(shots / f"{world}-{name}-{vname}.png"),
                                                    full_page=(name != "index"))
                        await ctx.close()
                finally:
                    srv.terminate()
            await browser.close()
    print(f"capitol layout audit: {checks} page loads across {len(worlds)} worlds, {findings} finding(s)")
    return 1 if findings else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--worlds", default=",".join(WORLDS), help="comma-separated fixture worlds")
    ap.add_argument("--shots", type=Path, default=None, help="directory to save screenshots into")
    ap.add_argument("--chromium", default=os.environ.get("CAPITOL_CHROMIUM"),
                    help="path to a Chromium binary (default: Playwright's own)")
    args = ap.parse_args(argv)
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("playwright is not installed: pip install playwright && python -m playwright install chromium", file=sys.stderr)
        return 2
    worlds = tuple(w.strip() for w in args.worlds.split(",") if w.strip())
    for w in worlds:
        if not (FIXTURES / w).is_dir():
            print(f"no fixture world {w!r} under {FIXTURES}", file=sys.stderr)
            return 2
    return asyncio.run(run(worlds, args.shots, args.chromium))


if __name__ == "__main__":
    sys.exit(main())
