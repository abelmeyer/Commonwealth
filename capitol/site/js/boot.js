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
    trading: "Trading", testing: "Testing", research: "Research", graveyard: "Graveyard",
    data: "Data", ledger: "Ledger", arenamap: "Arena map"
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
      // the Quantbot lives inside the stages here (the desktop panel, the
      // phone pill and sheet); a page-level copy would duplicate its ids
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
    var shown = 0;
    Array.prototype.forEach.call(rows, function (row) {
      var show = groups.every(function (g) {
        return (row.getAttribute("data-" + g.key) || "") === g.val;
      });
      row.hidden = !show;
      if (show) { shown += 1; }
    });
    var msg = list.querySelector(".sb-empty--filter");
    if (msg) {
      var book = null;
      groups.forEach(function (g) { if (g.key === "book") { book = g.val; } });
      var text = (rows.length > 0 && shown === 0 && book && FILTER_EMPTY[book]) ? FILTER_EMPTY[book]
        : (rows.length > 0 && shown === 0 ? "No strategy matches this filter" : "");
      msg.textContent = text;
      msg.hidden = !text;
    }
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

  /**
   * The Atlas, as the canvas behaves. Two fixed stages (1440×900, 390×844)
   * are scaled to fit the viewport; the needle follows the pointer around
   * the dial in stage coordinates with an unwrapped angle (never the long
   * way round), rests purple, flashes red on a click that lands on nothing
   * and green on a door — and only then follows the link, so the green is
   * seen. On the phone a first tap on a door selects it (shows its line and
   * points the needle), a second tap follows it. Clicks inside the
   * scoreboard, the breakdown or the Quantbot are none of these.
   */
  var FILTER_EMPTY = {live: "No live strategies · awaits first deployment",
    paper: "No paper strategies · awaits first shadow run"};

  function fitAtlas() {
    var atlas = document.getElementById("atlas");
    if (!atlas) { return; }
    var vw = document.documentElement.clientWidth;
    var vh = window.innerHeight || vw;
    var phone = vw <= 720;
    var stages = atlas.querySelectorAll(".atlas-stage");
    Array.prototype.forEach.call(stages, function (stage) {
      var isPhone = stage.classList.contains("atlas-stage--phone");
      if (isPhone !== phone) { return; }
      var w = parseFloat(stage.getAttribute("data-w"));
      var h = parseFloat(stage.getAttribute("data-h"));
      var k = phone ? vw / w : Math.min(vw / w, vh / h, 1.2);
      if (phone) {
        // The canvas's phone stage is one 844px screen. A shorter phone
        // gets a shorter stage rather than a pill below the fold, and a
        // stage never shorter than its doors plus the pill's thumb zone.
        var need = 0, dests = stage.querySelectorAll(".dest .lab");
        Array.prototype.forEach.call(dests, function (lab) {
          var bottom = parseFloat(lab.style.top) + lab.offsetHeight;
          if (bottom > need) { need = bottom; }
        });
        h = Math.max(need + 92, Math.min(h, Math.floor(vh / k)));
      }
      stage.style.height = h + "px";
      stage.style.transform = "scale(" + k + ")";
      stage.style.marginLeft = Math.max(0, (vw - w * k) / 2) + "px";
      stage.setAttribute("data-k", String(k));
      atlas.style.height = (h * k) + "px";
    });
  }

  function bindAtlas() {
    var atlas = document.getElementById("atlas");
    if (!atlas) { return; }
    var toast = document.getElementById("toast");
    var brk = document.getElementById("brk");
    var last = {};
    var flashTimer = null;

    fitAtlas();
    window.addEventListener("resize", fitAtlas);

    function activeStage() {
      var stages = atlas.querySelectorAll(".atlas-stage");
      for (var i = 0; i < stages.length; i++) { if (visible(stages[i])) { return stages[i]; } }
      return null;
    }
    function dialOf(stage) { return stage ? stage.querySelector(".dial") : null; }
    function point(stage, deg) {
      var dial = dialOf(stage);
      if (!dial) { return; }
      var id = stage.id;
      var rot = deg + 90;  // the canvas's needle points up at rest (-90°)
      if (last[id] === undefined) { last[id] = 0; }
      while (rot - last[id] > 180) { rot -= 360; }
      while (rot - last[id] < -180) { rot += 360; }
      last[id] = rot;
      Array.prototype.forEach.call(dial.querySelectorAll(".needle, .needle-glow"), function (n) {
        n.style.transform = "rotate(" + rot + "deg)";
      });
    }
    function flash(stage, kind) {
      var dial = dialOf(stage);
      if (!dial) { return; }
      dial.classList.remove("miss", "hit");
      dial.classList.add(kind);
      if (flashTimer) { clearTimeout(flashTimer); }
      flashTimer = setTimeout(function () { dial.classList.remove("miss", "hit"); }, 550);
    }
    function say(text) { if (toast) { toast.textContent = text; } }
    function stageXY(stage, clientX, clientY) {
      var r = stage.getBoundingClientRect();
      var k = parseFloat(stage.getAttribute("data-k")) || 1;
      return {x: (clientX - r.left) / k, y: (clientY - r.top) / k};
    }
    function angleAt(stage, clientX, clientY) {
      var p = stageXY(stage, clientX, clientY);
      var cx = parseFloat(stage.getAttribute("data-cx")), cy = parseFloat(stage.getAttribute("data-cy"));
      return Math.atan2(p.y - cy, p.x - cx) * 180 / Math.PI;
    }
    function nearestDoor(stage, deg) {
      var best = null, bestD = 1e9;
      Array.prototype.forEach.call(stage.querySelectorAll(".dest"), function (d) {
        var a = parseFloat(d.getAttribute("data-angle"));
        var diff = Math.abs(((deg - a) % 360 + 540) % 360 - 180);
        if (diff < bestD) { bestD = diff; best = d; }
      });
      return best;
    }
    function isChrome(el) { return !!closest(el, ".score, .brk, .qb, .wordmark, .sb-bar, .ptop, .sheet, .scrim, .dial-centre"); }
    function clearSelection(stage) {
      Array.prototype.forEach.call(stage.querySelectorAll(".dest.on"), function (d) {
        d.classList.remove("on");
        var sub = d.querySelector(".sub");
        if (sub && stage.classList.contains("atlas-stage--phone")) { sub.hidden = true; }
      });
    }

    atlas.addEventListener("pointermove", function (e) {
      if (e.pointerType === "touch") { return; }
      if (isChrome(e.target)) { return; }
      var stage = activeStage();
      if (stage && closest(e.target, ".atlas-stage") === stage) { point(stage, angleAt(stage, e.clientX, e.clientY)); }
    });
    atlas.addEventListener("pointerleave", function () {
      var stage = activeStage();
      if (stage) { point(stage, -90); }
    });

    atlas.addEventListener("click", function (e) {
      var stage = activeStage();
      if (!stage || closest(e.target, ".atlas-stage") !== stage) { return; }
      if (isChrome(e.target)) { return; }
      var door = closest(e.target, ".dest");
      var phone = stage.classList.contains("atlas-stage--phone");
      if (door) {
        e.preventDefault();
        var ang = parseFloat(door.getAttribute("data-angle"));
        var href = door.getAttribute("href");
        point(stage, ang);
        flash(stage, "hit");
        if (phone && !door.classList.contains("on")) {
          clearSelection(stage);
          door.classList.add("on");
          var sub = door.querySelector(".sub");
          if (sub) { sub.hidden = false; }
          say(door.getAttribute("aria-label") + " — tap again to open");
          return;
        }
        say("Opening " + door.getAttribute("data-label"));
        setTimeout(function () { if (href) { location.href = href; } }, reducedMotion() ? 0 : 220);
        return;
      }
      // the background: a miss
      var deg = angleAt(stage, e.clientX, e.clientY);
      point(stage, deg);
      flash(stage, "miss");
      clearSelection(stage);
      var near = nearestDoor(stage, deg);
      say(near ? "Nothing here — nearest door: " + near.getAttribute("data-label") : "Nothing here");
    });

    // the dial's chevron: breakdown panel (desktop) or sheet (phone)
    atlas.addEventListener("click", function (e) {
      var open = closest(e.target, ".dial-open");
      if (!open) { return; }
      e.stopPropagation();
      var stage = closest(open, ".atlas-stage");
      if (stage && stage.classList.contains("atlas-stage--phone")) { openSheet("break"); return; }
      if (!brk) { return; }
      var show = brk.hidden;
      brk.hidden = !show;
      open.setAttribute("aria-expanded", show ? "true" : "false");
      open.textContent = show ? "▴" : "▾";
    }, true);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (brk && !brk.hidden) { brk.hidden = true; var o = atlas.querySelector(".atlas-stage--desktop .dial-open"); if (o) { o.setAttribute("aria-expanded", "false"); o.textContent = "▾"; } }
        closeSheet();
      }
    });
    // keyboard: focusing a door points the needle at it
    atlas.addEventListener("focusin", function (e) {
      var door = closest(e.target, ".dest");
      var stage = activeStage();
      if (door && stage) { point(stage, parseFloat(door.getAttribute("data-angle"))); }
    });

    // phone sheets
    var sheet = document.getElementById("sheet");
    var scrim = document.getElementById("sheet-scrim");
    var titles = {score: "Scoreboard", "break": "Where the money is", bot: "Quantbot"};
    function openSheet(kind) {
      if (!sheet) { return; }
      sheet.hidden = false;
      if (scrim) { scrim.hidden = false; }
      sheet.setAttribute("data-sheet", kind);
      sheet.setAttribute("aria-label", titles[kind] || "");
      Array.prototype.forEach.call(sheet.querySelectorAll(".sheet-body"), function (b) {
        b.hidden = b.getAttribute("data-sheet") !== kind;
      });
      var t = document.getElementById("sheet-title");
      if (t) { t.textContent = titles[kind] || ""; }
      var bar = atlas.querySelector(".sb-bar");
      if (bar) { bar.setAttribute("aria-expanded", kind === "score" ? "true" : "false"); }
      var focusEl = sheet.querySelector(kind === "bot" ? "input" : ".sheet-close");
      if (focusEl) { focusEl.focus(); }
    }
    function closeSheet() {
      if (!sheet || sheet.hidden) { return; }
      sheet.hidden = true;
      if (scrim) { scrim.hidden = true; }
      var bar = atlas.querySelector(".sb-bar");
      if (bar) { bar.setAttribute("aria-expanded", "false"); }
    }
    atlas.addEventListener("click", function (e) {
      if (closest(e.target, ".sb-bar")) { e.stopPropagation(); openSheet("score"); }
      else if (closest(e.target, ".qb-pill--phone")) { e.stopPropagation(); openSheet("bot"); }
      else if (closest(e.target, ".sheet-close") || closest(e.target, ".scrim")) { e.stopPropagation(); closeSheet(); }
    }, true);
  }

  /** Quantbot (desktop pill + panel): says it is not connected, and means it. */
  function bindQuantbot() {
    var pill = document.getElementById("qb-pill");
    var panel = document.getElementById("qb-panel");
    if (pill && panel) {
      var setOpen = function (open) {
        panel.hidden = !open;
        pill.setAttribute("aria-expanded", open ? "true" : "false");
        var input = panel.querySelector("input");
        if (open && input) { input.focus(); } else if (!open) { pill.focus(); }
      };
      pill.addEventListener("click", function (e) { e.stopPropagation(); setOpen(panel.hidden); });
      var closeBtn = panel.querySelector(".qb-close");
      if (closeBtn) { closeBtn.addEventListener("click", function () { setOpen(false); }); }
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !panel.hidden) { setOpen(false); }
      });
    }
    // every Quantbot input (panel or sheet) answers the same honest line
    Array.prototype.forEach.call(document.querySelectorAll(".qb-in"), function (form) {
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var input = form.querySelector("input");
        var log = document.getElementById(form.getAttribute("data-log") || "qb-log");
        if (!input || !log) { return; }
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
