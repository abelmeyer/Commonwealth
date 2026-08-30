/* The Capitol — the only file that touches the document or the network.
 *
 * The network surface is exactly this: fetch("./data/" + name + ".json") for
 * names drawn from the frozen list below. Same origin, relative path, no host
 * anywhere, no credentials, no analytics, no CDN. A test parses this file and
 * fails if any other fetch appears.
 *
 * Failure isolation is the other job here. Every file is fetched
 * independently and every panel is rendered inside its own try/catch, so one
 * unreadable snapshot blanks one panel and leaves the rest of the page intact.
 */
(function () {
  "use strict";

  var inNode = (typeof require !== "undefined" && typeof module !== "undefined");
  var VM = inNode ? require("./viewmodel.js") : globalThis.CapitolVM;
  var R = inNode ? require("./render.js") : globalThis.CapitolRender;

  var SNAPSHOTS = [
    "meta",
    "arena_map",
    "cornucopia",
    "tributes",
    "verdicts",
    "calibration",
    "fillsim",
    "safeguards",
    "spend",
    "trials"
  ];

  var PAGE_NEEDS = {
    index: ["meta", "arena_map", "cornucopia", "spend", "trials"],
    tributes: ["meta", "tributes"],
    calibration: ["meta", "calibration"],
    fillsim: ["meta", "fillsim"],
    safeguards: ["meta", "safeguards"],
    gauntlet: ["meta", "verdicts"],
    killwall: ["meta", "verdicts", "tributes"],
    glossary: ["meta"]
  };

  function load(name) {
    if (SNAPSHOTS.indexOf(name) === -1) {
      return Promise.resolve(null);
    }
    return fetch("./data/" + name + ".json", {cache: "no-store"})
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  }

  function loadAll(names) {
    return Promise.all(names.map(load)).then(function (values) {
      var out = {};
      names.forEach(function (n, i) { out[n] = values[i]; });
      return out;
    });
  }

  /** One panel's worth of markup, or a could-not-read panel in its place. */
  function guard(label, fn) {
    try {
      return fn();
    } catch (e) {
      return R.section("failed-" + label, label,
        "This panel could not be rendered.",
        R.stateBlock("unavailable",
          "the page failed to build this panel from its snapshot (" + String(e && e.message) + ")",
          ""));
    }
  }

  function pageMarkup(page, files, nowIso) {
    var parts = [];
    parts.push(R.freshnessBanner(VM.freshness(files.meta, nowIso)));

    if (page === "index") {
      // The map leads (operator, 2026-08-29): the universe first, the
      // cockpit's vitals beneath it. Navigation IS the picture.
      parts.push(guard("The Arena Map", function () {
        return R.arenaSection(VM.arenaMap(files.arena_map, nowIso));
      }));
      parts.push(guard("Cockpit", function () {
        return R.cockpitStrip(VM.cockpit({
          meta: files.meta,
          cornucopia: files.cornucopia,
          spend: files.spend,
          trials: files.trials
        }));
      }));
    } else if (page === "tributes") {
      parts.push(guard("Tribute dossiers", function () {
        return R.tributesSection(VM.tributes(files.tributes));
      }));
    } else if (page === "calibration") {
      parts.push(guard("The calibration decision trail", function () {
        return R.calibrationSection(VM.calibration(files.calibration));
      }));
    } else if (page === "fillsim") {
      parts.push(guard("Fill-simulator honesty", function () {
        return R.fillsimSection(VM.fillsim(files.fillsim));
      }));
    } else if (page === "safeguards") {
      parts.push(guard("The safeguard board", function () {
        return R.safeguardsSection(VM.safeguards(files.safeguards));
      }));
    } else if (page === "gauntlet") {
      parts.push(guard("The Gauntlet Walk", function () {
        return R.emptyFrameSection(VM.emptyFrame("gauntlet", files.verdicts, "verdicts"));
      }));
    } else if (page === "killwall") {
      parts.push(guard("The Kill Wall", function () {
        return R.emptyFrameSection(VM.emptyFrame("killwall", files.verdicts, "verdicts"));
      }));
    } else if (page === "glossary") {
      parts.push(R.section("glossary", "Plain language",
        "Every term of art this site uses, in one clause each.", R.glossaryList()));
    }

    parts.push(guard("Provenance", function () {
      return R.provenanceFooter(files.meta);
    }));
    return parts.join("");
  }

  function start() {
    var body = document.body;
    var page = body.getAttribute("data-page") || "index";
    var host = document.getElementById("app");
    if (!host) { return; }
    var names = PAGE_NEEDS[page] || ["meta"];
    loadAll(names).then(function (files) {
      var nowIso = new Date().toISOString();
      host.innerHTML = pageMarkup(page, files, nowIso);
      body.setAttribute("data-ready", "1");
    });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", start);
    } else {
      start();
    }
  }

  var api = {
    SNAPSHOTS: SNAPSHOTS,
    PAGE_NEEDS: PAGE_NEEDS,
    pageMarkup: pageMarkup
  };
  if (inNode) { module.exports = api; }
  globalThis.CapitolBoot = api;
}());
