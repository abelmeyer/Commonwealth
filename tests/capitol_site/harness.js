/* Test harness: run the SHIPPED site JavaScript over a fixture world and print
 * the result as JSON on stdout.
 *
 * This is the only way the Python suite can assert on what the browser will
 * actually draw without a browser. It requires the real files from
 * capitol/site/js/ — nothing is re-implemented here — so a change to a
 * renderer shows up in the Python assertions immediately.
 *
 *   node tests/capitol_site/harness.js <fixture-dir> <now-iso>
 */
"use strict";

const fs = require("fs");
const path = require("path");

const SITE = path.resolve(__dirname, "..", "..", "capitol", "site", "js");
const VM = require(path.join(SITE, "viewmodel.js"));
const MAP = require(path.join(SITE, "arenamap.js"));
require(path.join(SITE, "render.js"));
const BOOT = require(path.join(SITE, "boot.js"));

const dir = process.argv[2];
const nowIso = process.argv[3] || "2026-08-11T06:00:00Z";

function read(name) {
  const p = path.join(dir, name + ".json");
  if (!fs.existsSync(p)) { return null; }
  try {
    return JSON.parse(fs.readFileSync(p, "utf8"));
  } catch (e) {
    return null;
  }
}

const files = {};
BOOT.SNAPSHOTS.forEach(function (n) { files[n] = read(n); });

const pages = {};
Object.keys(BOOT.PAGE_NEEDS).forEach(function (page) {
  pages[page] = BOOT.pageMarkup(page, files, nowIso);
});

/* Probes: values the Python mirror re-computes independently, so
 * test_js_parity.py can prove the mirror has not drifted from the site. */
const PROBE_SEEDS = ["", "a", "gauntlet:0:gate 1", "ledger:1:2026-08", "zone_8:47:", "µ✓"];
const PROBE_NUMBERS = [0, 1, -1, 0.5, 1.005, 4.7085, 12.0, 1234567.891, 1e-7];

const out = {
  now: nowIso,
  probe_units: PROBE_SEEDS.map(function (s) { return VM.unit(s); }),
  probe_hashes: PROBE_SEEDS.map(function (s) { return VM.hash32(s); }),
  probe_num_0: PROBE_NUMBERS.map(function (n) { return VM.num(n, 0); }),
  probe_num_3: PROBE_NUMBERS.map(function (n) { return VM.num(n, 3); }),
  probe_num_raw: PROBE_NUMBERS.map(function (n) { return VM.num(n); }),
  probe_count: PROBE_NUMBERS.map(function (n) { return VM.count(n); }),
  probe_missing: [null, undefined, "", "abc", {}, [], true, false].map(function (v) {
    return [VM.num(v), VM.count(v), VM.text(v)];
  }),
  probe_hrefs: ["index.html", "index.html#cockpit", "cryochamber.html",
    "https://evil.example.com/x.html", "//evil.example.com/x.html",
    "javascript:alert(1)", "../../etc/passwd", "sub/dir/index.html"].map(function (h) {
    return VM.safeHref(h);
  }),
  probe_freshness: ["2026-08-11T00:20:00Z", "2026-08-12T00:20:00Z", "2026-08-14T00:20:00Z",
    "2026-09-14T00:20:00Z"].map(function (t) {
    return VM.freshness({schema_version: 1, name: "meta",
      provenance: {status: "live", generated_at_utc: "2026-08-11T00:20:00Z"}, data: {}}, t);
  }),
  freshness: VM.freshness(files.meta, nowIso),
  arena_map: VM.arenaMap(files.arena_map, nowIso),
  arena_layout: MAP.layout(VM.arenaMap(files.arena_map, nowIso)),
  cockpit: VM.cockpit({
    meta: files.meta,
    cornucopia: files.cornucopia,
    spend: files.spend,
    trials: files.trials
  }),
  tributes: VM.tributes(files.tributes),
  factors: VM.factors(files.factors),
  dsr: VM.dsr(files.dsr),
  calibration: VM.calibration(files.calibration),
  fillsim: VM.fillsim(files.fillsim),
  safeguards: VM.safeguards(files.safeguards),
  observatory: VM.observatory(files.observatory),
  gauntlet_frame: VM.emptyFrame("gauntlet", files.verdicts, "verdicts"),
  killwall_frame: VM.emptyFrame("killwall", files.verdicts, "verdicts"),
  envelopes: BOOT.SNAPSHOTS.reduce(function (acc, n) {
    acc[n] = VM.envelope(files[n], n).state;
    return acc;
  }, {}),
  pages: pages
};

process.stdout.write(JSON.stringify(out));
