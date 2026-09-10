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
 *
 * Behaviour (the needle, filters, tabs, Quantbot) is wired here by event
 * delegation on the rendered markup — never inline handlers — and it is all
 * presentation: nothing here can write anywhere.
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
    "trials",
    "registry"
  ];

  var PAGE_NEEDS = {
    index: ["meta", "cornucopia", "tributes", "verdicts", "spend", "trials"],
    trading: ["meta", "tributes"],
    testing: ["meta", "tributes", "verdicts", "trials"],
    research: ["meta", "tributes", "verdicts", "registry"],
    graveyard: ["meta", "tributes", "verdicts", "registry"],
    data: ["meta", "cornucopia", "calibration", "fillsim", "safeguards", "spend", "trials"],
    ledger: ["meta", "spend"],
    arenamap: ["meta", "arena_map", "cornucopia"],
    cockpit: ["meta", "cornucopia", "spend", "trials"],
    tributes: ["meta", "tributes"],
    calibration: ["meta", "calibration"],
    fillsim: ["meta", "fillsim"],
    safeguards: ["meta", "safeguards"],
    gauntlet: ["meta", "verdicts"],
    killwall: ["meta", "verdicts", "tributes"],
    glossary: ["meta"]
  };

  /** The crumb each star-map page shows after ATLAS. */
  var PAGE_TITLES = {
    trading: "TRADING", testing: "TESTING", research: "RESEARCH", graveyard: "GRAVEYARD",
    data: "DATA", ledger: "LEDGER", arenamap: "ARENA MAP"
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
    var fresh = VM.freshness(files.meta, nowIso);
    var starMap = Object.prototype.hasOwnProperty.call(PAGE_TITLES, page) && page !== "arenamap";

    if (page === "index") {
      // The Atlas: the whole viewport is the map; its stamp lives in the
      // brand corner, and the legend + provenance sit below the fold.
      parts.push(R.sky(page));
      parts.push(guard("The Atlas", function () {
        return R.atlasPage(VM.atlas(files, nowIso));
      }));
      parts.push('<div class="atlas-below">');
      parts.push(guard("Provenance", function () { return R.provenanceFooter(files.meta); }));
      parts.push("</div>");
      parts.push(R.quantbot());
      return parts.join("");
    }

    if (starMap) {
      parts.push(R.sky(page));
      parts.push(R.topbar(fresh, PAGE_TITLES[page]));
    } else if (page !== "arenamap") {
      parts.push(R.freshnessBanner(fresh));
    }

    if (page === "ledger") {
      parts.push(guard("Ledger", function () { return R.ledgerPage(VM.ledger(files)); }));
    } else if (page === "research") {
      parts.push(guard("Research", function () { return R.researchPage(VM.research(files)); }));
    } else if (page === "data") {
      parts.push(guard("Data", function () { return R.dataPage(VM.dataPage(files, nowIso)); }));
    } else if (page === "testing") {
      parts.push(guard("Testing", function () { return R.testingPage(VM.testing(files)); }));
    } else if (page === "graveyard") {
      parts.push(guard("Graveyard", function () { return R.graveyardPage(VM.graveyard(files)); }));
    } else if (page === "trading") {
      parts.push(guard("Trading", function () { return R.tradingPage(VM.trading(files)); }));
    } else if (page === "arenamap") {
      // The record graph (the first landing view): the map is the opening
      // screen, so its freshness banner sits below the fold with the health board.
      parts.push(guard("The Arena Map", function () {
        return R.arenaHero(
          VM.arenaMap(files.arena_map, nowIso),
          VM.incidents(files, nowIso)
        );
      }));
      parts.push(R.topbar(fresh, PAGE_TITLES[page]));
      parts.push(guard("Health", function () {
        return R.incidentsSection(VM.incidents(files, nowIso));
      }));
      parts.push(guard("The map, in words", function () {
        return R.arenaLegendSection(VM.arenaMap(files.arena_map, nowIso));
      }));
    } else if (page === "cockpit") {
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
    if (starMap || page === "arenamap") { parts.push(R.quantbot()); }
    return parts.join("");
  }

  // ------------------------------------------------------------ behaviour
  // Everything below runs only in a browser, after the markup is in place.
  // It reads the DOM and toggles classes/attributes; it never fetches, never
  // stores, never writes anywhere but the page.

  function closest(el, selector) {
    while (el && el.nodeType === 1) {
      if (el.matches(selector)) { return el; }
      el = el.parentNode;
    }
    return null;
  }

  function reducedMotion() {
    return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function visible(el) { return !!el && el.getClientRects().length > 0; }

  /** Filters: one pressed chip per group; a row shows when every group agrees. */
  function applyFilters(group) {
    var listId = group.getAttribute("data-list");
    var list = listId ? document.getElementById(listId) : null;
    if (!list) { return; }
    var groups = [];
    var all = document.querySelectorAll('.filters[data-list="' + listId + '"]');
    Array.prototype.forEach.call(all, function (g) {
      var on = g.querySelector('.filter[aria-pressed="true"]');
      if (on && on.getAttribute("data-key") !== "all") {
        groups.push({key: on.getAttribute("data-key"), val: on.getAttribute("data-val")});
      }
    });
    var rows = list.querySelectorAll("[data-book], [data-cause], [data-district]");
    Array.prototype.forEach.call(rows, function (row) {
      var show = groups.every(function (g) {
        return (row.getAttribute("data-" + g.key) || "") === g.val;
      });
      row.hidden = !show;
    });
  }

  function bindCommon(host) {
    host.addEventListener("click", function (e) {
      var t = e.target;
      var expand = closest(t, ".row-expand");
      if (expand) {
        var open = expand.getAttribute("aria-expanded") !== "true";
        expand.setAttribute("aria-expanded", open ? "true" : "false");
        var body = document.getElementById(expand.getAttribute("aria-controls"));
        if (body) { body.hidden = !open; }
        var row = closest(expand, ".sb-row");
        if (row) { row.classList.toggle("open", open); }
        return;
      }
      var filter = closest(t, ".filter");
      if (filter) {
        var group = closest(filter, ".filters");
        if (group) {
          Array.prototype.forEach.call(group.querySelectorAll(".filter"), function (f) {
            f.setAttribute("aria-pressed", f === filter ? "true" : "false");
          });
          applyFilters(group);
        }
        return;
      }
      var tab = closest(t, ".tab");
      if (tab) { selectTab(tab.getAttribute("data-tab")); return; }
      var toggle = closest(t, ".sb-toggle");
      if (toggle) {
        var board = closest(toggle, ".score");
        var isOpen = toggle.getAttribute("aria-expanded") !== "true";
        toggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        if (board) { board.classList.toggle("open", isOpen); }
      }
    });
  }

  function selectTab(name) {
    Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tb) {
      tb.setAttribute("aria-selected", tb.getAttribute("data-tab") === name ? "true" : "false");
    });
    Array.prototype.forEach.call(document.querySelectorAll(".tabpanel"), function (p) {
      p.hidden = p.getAttribute("data-tab") !== name;
    });
  }

  function bindTabsFromHash() {
    var hash = (location.hash || "").replace("#", "");
    if (hash && document.querySelector('.tabpanel[data-tab="' + hash + '"]')) { selectTab(hash); }
  }

  /** Quantbot: a panel that says it is not connected, and means it. */
  function bindQuantbot() {
    var pill = document.getElementById("qb-pill");
    var panel = document.getElementById("qb-panel");
    var scrim = document.getElementById("qb-scrim");
    var form = document.getElementById("qb-form");
    var log = document.getElementById("qb-log");
    var input = document.getElementById("qb-input");
    if (!pill || !panel) { return; }
    function setOpen(open) {
      panel.hidden = !open;
      if (scrim) { scrim.hidden = !open; }
      pill.setAttribute("aria-expanded", open ? "true" : "false");
      if (open && input) { input.focus(); } else { pill.focus(); }
    }
    pill.addEventListener("click", function () { setOpen(panel.hidden); });
    var closeBtn = panel.querySelector(".qb-close");
    if (closeBtn) { closeBtn.addEventListener("click", function () { setOpen(false); }); }
    if (scrim) { scrim.addEventListener("click", function () { setOpen(false); }); }
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !panel.hidden) { setOpen(false); }
    });
    if (form && log && input) {
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var text = input.value.trim();
        if (!text) { return; }
        var you = document.createElement("div");
        you.className = "msg msg--you";
        you.textContent = text;
        var bot = document.createElement("div");
        bot.className = "msg msg--bot";
        bot.textContent = "Not connected. Track CB is not built, so this went nowhere — the "
          + "snapshot files on this page are the only source there is.";
        log.appendChild(you);
        log.appendChild(bot);
        log.scrollTop = log.scrollHeight;
        input.value = "";
      });
    }
  }

  /**
   * The needle. It follows the pointer around the dial (unwrapped, so it
   * never spins the long way round), rests purple, flashes red on a click
   * that lands on nothing and green on a click that lands on a door — and
   * only then follows the link, so the green is seen. Clicks inside the
   * scoreboard, the breakdown or the Quantbot are not "misses": the needle
   * ignores them entirely.
   */
  function bindAtlas() {
    var atlas = document.getElementById("atlas");
    if (!atlas) { return; }
    var toast = document.getElementById("toast");
    var brk = document.getElementById("brk");
    var last = null;
    var flashTimer = null;
    var toastTimer = null;

    function activeSvg() {
      var svgs = atlas.querySelectorAll(".atlas-svg");
      for (var i = 0; i < svgs.length; i++) { if (visible(svgs[i])) { return svgs[i]; } }
      return null;
    }
    function needleOf(svg) { return svg ? svg.querySelector(".needle") : null; }
    function restOf(svg) {
      var n = needleOf(svg);
      return n ? parseFloat(n.getAttribute("data-rest")) || 0 : 0;
    }
    function point(svg, deg) {
      var n = needleOf(svg);
      if (!n) { return; }
      if (last === null) { last = restOf(svg); }
      // shortest way round
      while (deg - last > 180) { deg -= 360; }
      while (deg - last < -180) { deg += 360; }
      last = deg;
      n.style.transform = "rotate(" + deg + "deg)";
    }
    function flash(kind, svg) {
      var n = needleOf(svg);
      if (!n) { return; }
      n.classList.remove("miss", "hit");
      n.classList.add(kind);
      if (flashTimer) { clearTimeout(flashTimer); }
      flashTimer = setTimeout(function () { n.classList.remove("miss", "hit"); }, kind === "miss" ? 650 : 900);
    }
    function say(text, kind) {
      if (!toast) { return; }
      toast.textContent = text;
      toast.className = "toast on " + kind;
      if (toastTimer) { clearTimeout(toastTimer); }
      toastTimer = setTimeout(function () { toast.className = "toast"; }, 1600);
    }
    function angleTo(svg, clientX, clientY) {
      var hub = svg.querySelector(".hub").getBoundingClientRect();
      var cx = hub.left + hub.width / 2, cy = hub.top + hub.height / 2;
      return Math.atan2(clientY - cy, clientX - cx) * 180 / Math.PI;
    }
    function nearestDoor(svg, deg) {
      var best = null, bestD = 1e9;
      Array.prototype.forEach.call(svg.querySelectorAll(".dest"), function (d) {
        var a = parseFloat(d.getAttribute("data-angle"));
        var diff = Math.abs(((deg - a) % 360 + 540) % 360 - 180);
        if (diff < bestD) { bestD = diff; best = d; }
      });
      return best;
    }

    atlas.addEventListener("pointermove", function (e) {
      if (e.pointerType === "touch") { return; }
      if (closest(e.target, ".score, .brk, .qb, .atlas-brand")) { return; }
      var svg = activeSvg();
      if (!svg) { return; }
      point(svg, angleTo(svg, e.clientX, e.clientY));
    });

    atlas.addEventListener("click", function (e) {
      if (closest(e.target, ".score, .brk, .qb, .atlas-brand, .toast")) { return; }
      var svg = activeSvg();
      if (!svg) { return; }
      var open = closest(e.target, ".ring-open");
      if (open) { toggleBreakdown(open); return; }
      var door = closest(e.target, ".dest");
      var deg = angleTo(svg, e.clientX, e.clientY);
      if (door) {
        e.preventDefault();
        point(svg, parseFloat(door.getAttribute("data-angle")));
        flash("hit", svg);
        say("→ " + door.getAttribute("data-label"), "hit");
        var href = door.getAttribute("href");
        setTimeout(function () { if (href) { location.href = href; } }, reducedMotion() ? 0 : 220);
        return;
      }
      point(svg, deg);
      flash("miss", svg);
      var near = nearestDoor(svg, deg);
      say(near ? "Nothing here — nearest door: " + near.getAttribute("data-label") : "Nothing here", "miss");
    });

    function toggleBreakdown(control) {
      if (!brk) { return; }
      var open = brk.hidden;
      brk.hidden = !open;
      Array.prototype.forEach.call(atlas.querySelectorAll(".ring-open"), function (c) {
        c.setAttribute("aria-expanded", open ? "true" : "false");
      });
      if (!open && control && control.focus) { control.focus(); }
    }
    atlas.addEventListener("keydown", function (e) {
      var open = closest(e.target, ".ring-open");
      if (open && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggleBreakdown(open); }
      if (e.key === "Escape" && brk && !brk.hidden) { toggleBreakdown(null); }
    });
    // keyboard: focusing a door points the needle at it
    atlas.addEventListener("focusin", function (e) {
      var door = closest(e.target, ".dest");
      var svg = activeSvg();
      if (door && svg) { point(svg, parseFloat(door.getAttribute("data-angle"))); }
    });
    atlas.addEventListener("pointerleave", function () {
      var svg = activeSvg();
      if (svg) { point(svg, restOf(svg)); }
    });
  }

  function bind(page, host) {
    bindCommon(host);
    bindQuantbot();
    if (page === "index") { bindAtlas(); }
    if (page === "graveyard") {
      bindTabsFromHash();
      window.addEventListener("hashchange", bindTabsFromHash);
    }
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
      try { bind(page, host); } catch (e) { /* behaviour is optional; the markup stands */ }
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
