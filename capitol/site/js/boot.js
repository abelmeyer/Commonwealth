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
 *
 * The page also re-reads its own snapshots on a timer and re-renders through
 * the same pageMarkup() path (D-153) — see § "refreshing" below. That adds no
 * network surface: a tick calls the same load() as the first render.
 */
(function () {
  "use strict";

  var inNode = (typeof require !== "undefined" && typeof module !== "undefined");
  var VM = inNode ? require("./viewmodel.js") : globalThis.CapitolVM;
  var R = inNode ? require("./render.js") : globalThis.CapitolRender;

  /**
   * How often the page re-reads its snapshots, in milliseconds (D-153).
   *
   * 30s is deliberately faster than the exporter's own 10-minute cadence: the
   * page cannot be fresher than the files on disk, but the reader should never
   * have to wonder whether what they are looking at is the newest export. The
   * cost of a tick is twelve conditional GETs against localhost.
   */
  var REFRESH_MS = 30000;

  var SNAPSHOTS = [
    "meta",
    "alerts",
    "arena_map",
    "cornucopia",
    "recorder",
    "tributes",
    "verdicts",
    "factors",
    "dsr",
    "calibration",
    "fillsim",
    "safeguards",
    "spend",
    "trials",
    "registry",
    "datasets",
    "observatory"
  ];

  var PAGE_NEEDS = {
    index: ["alerts", "meta", "cornucopia", "tributes", "verdicts", "spend", "trials"],
    trading: ["alerts", "meta", "tributes"],
    testing: ["alerts", "meta", "tributes", "verdicts", "trials", "dsr"],
    research: ["alerts", "meta", "tributes", "verdicts", "registry"],
    graveyard: ["alerts", "meta", "tributes", "verdicts", "registry"],
    data: ["alerts", "meta", "cornucopia", "recorder", "datasets", "calibration", "fillsim", "safeguards", "spend", "trials"],
    ledger: ["alerts", "meta", "spend"],
    arenamap: ["alerts", "meta", "arena_map", "cornucopia"],
    cockpit: ["alerts", "meta", "cornucopia", "spend", "trials"],
    tributes: ["alerts", "meta", "tributes", "factors"],
    calibration: ["alerts", "meta", "calibration"],
    fillsim: ["alerts", "meta", "fillsim"],
    safeguards: ["alerts", "meta", "safeguards"],
    observatory: ["alerts", "meta", "observatory"],
    gauntlet: ["alerts", "meta", "verdicts"],
    killwall: ["alerts", "meta", "verdicts", "tributes"],
    glossary: ["alerts", "meta"]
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
      parts.push(R.topbar(fresh, PAGE_TITLES[page], VM.alerts(files)));
    } else if (page !== "arenamap") {
      // the secondary pages have no crumb bar, so the chip rides beside the
      // freshness banner — every page carries it, which is the whole point
      parts.push('<div class="topbar-right topbar-right--bare">'
        + R.alertChip(VM.alerts(files), true) + R.freshnessBanner(fresh) + "</div>");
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
      parts.push(R.topbar(fresh, PAGE_TITLES[page], VM.alerts(files)));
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
        return R.tributesSection(VM.tributes(files.tributes), VM.factors(files.factors));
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
    } else if (page === "observatory") {
      parts.push(guard("The Observatory", function () {
        return R.observatorySection(VM.observatory(files.observatory));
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

  /**
   * Run something exactly once per page load.
   *
   * bind() runs again after every refresh, because the markup it binds to has
   * just been replaced. Listeners on `document` and `window` survive that
   * replacement, so re-registering them would stack a new copy on every tick.
   * Anything attached above the rendered markup goes through here — and,
   * because it outlives the elements it acts on, looks its elements up by id
   * when it fires rather than closing over the ones that existed at bind time.
   */
  var boundOnce = {};
  function once(key, fn) {
    if (boundOnce[key] === true) { return; }
    boundOnce[key] = true;
    fn();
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
    once("common", function () { bindHostClicks(host); });
  }

  function bindHostClicks(host) {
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

  /**
   * The Atlas is fluid (D-147). The stage fills the viewport; the chrome
   * (scoreboard, wordmark, Quantbot) anchors to its edges at natural size;
   * only the orrery scales, through the variables every position in the
   * markup is written against (--cx, --cy, --k, --lw). Nothing re-renders
   * on resize and no type ever scales.
   *
   * Desktop (≥ 1200px): the scoreboard column is 420px (40 + 380); the
   * orrery is centred in what is left — on a 1440 viewport that is the
   * canvas's own 930 — and scaled to fit both the free width and the
   * height, never below 0.6 (the type is fixed, a smaller ring would crowd
   * it) nor above 1.25. On a 1440×900 viewport k is exactly 1. The 1200px
   * floor is measured, not chosen: at 1160 the TRADING label's box ends
   * exactly where the wordmark begins (the layout screen caught it), and at
   * 1200 they clear by 15px.
   *
   * Phone (< 1200px): full width; the dial sits between the scoreboard bar
   * and the pill's thumb zone; on a tablet the orrery grows to 1.6×. The
   * stage is one screen tall — the canvas's 844 on an 844 phone — and never
   * shorter than its doors plus the pill.
   */
  var SB_RIGHT = 420;
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function setGeometry(stage, g) {
    stage.style.setProperty("--cx", g.cx.toFixed(1) + "px");
    stage.style.setProperty("--cy", g.cy.toFixed(1) + "px");
    stage.style.setProperty("--k", g.k.toFixed(4));
    stage.style.setProperty("--ks", Math.min(g.k, 1).toFixed(4));
    stage.style.setProperty("--lw", g.lw + "px");
    stage.style.setProperty("--sw", g.w + "px");   // the stage width: percentages inside a door resolve to nothing
    stage.style.height = Math.round(g.h) + "px";
    stage.setAttribute("data-cx", g.cx.toFixed(1));
    stage.setAttribute("data-cy", g.cy.toFixed(1));
    stage.setAttribute("data-k", g.k.toFixed(4));
    // any shrink at all takes the shorter stamp: the long one fills the face at k = 1
    if (g.k < 0.98) { stage.classList.add("atlas-stage--sm"); } else { stage.classList.remove("atlas-stage--sm"); }
  }
  function desktopGeometry(vw, vh) {
    var h = Math.max(vh, 640);
    var free = vw - SB_RIGHT - 40;
    var lw = 170;
    // the orrery's width at k: 2·(330k + 24 + lw) less the 68px the canvas's
    // 170px label boxes overhang their text — 980 at k = 1, exactly the
    // canvas's free width. The narrow 128px boxes are filled by their text,
    // so they get no allowance.
    var kw = (free + 68 - 48 - 2 * lw) / 660;
    if (kw < 0.75) { lw = 128; kw = (free - 48 - 2 * lw) / 660; }
    var kh = (h - 218) / 644;   // doors and their labels, top to bottom, plus 20px each side
    var k = clamp(Math.min(kw, kh), 0.6, 1.25);
    return {cx: (SB_RIGHT + vw) / 2, cy: h / 2 + 10 * k, k: k, lw: k < 0.75 ? 128 : 170, h: h, w: vw};
  }
  function phoneGeometry(vw, vh) {
    var h = Math.max(vh, 560);
    var kh = ((h - 190) / 2 - 60) / 140;   // between the bar and the thumb zone
    var k = clamp(Math.min(vw / 390, kh), 1, 1.6);
    var cx = vw / 2;
    var cy = Math.round((h + 30) / 2 + 3);
    var top = cy - 140 * k - 40;
    if (top < 118) { cy += 118 - top; }
    var bottom = cy + 140 * k + 136;   // dot, label, the pill's zone
    if (bottom > h) { h = Math.ceil(bottom); }
    return {cx: cx, cy: cy, k: k, lw: Math.round(96 * k), h: h, w: vw};
  }
  function layoutAtlas() {
    var atlas = document.getElementById("atlas");
    if (!atlas) { return; }
    var vw = document.documentElement.clientWidth;
    var vh = window.innerHeight || vw;
    var desk = atlas.querySelector(".atlas-stage--desktop");
    var phone = atlas.querySelector(".atlas-stage--phone");
    if (desk) { setGeometry(desk, desktopGeometry(vw, vh)); }
    if (phone) { setGeometry(phone, phoneGeometry(vw, vh)); }
  }

  /**
   * Escape closes whatever is open, found by id at the moment the key is
   * pressed. The Escape listener lives on `document` and is registered once,
   * so it must not hold references to a breakdown panel or a sheet that a
   * later refresh has already replaced.
   */
  function closeOverlays() {
    var atlas = document.getElementById("atlas");
    var brk = document.getElementById("brk");
    if (brk && !brk.hidden) {
      brk.hidden = true;
      var chevron = atlas ? atlas.querySelector(".atlas-stage--desktop .dial-open") : null;
      if (chevron) { chevron.setAttribute("aria-expanded", "false"); chevron.textContent = "▾"; }
    }
    var sheet = document.getElementById("sheet");
    if (sheet && !sheet.hidden) {
      sheet.hidden = true;
      var scrim = document.getElementById("sheet-scrim");
      if (scrim) { scrim.hidden = true; }
      var bar = atlas ? atlas.querySelector(".sb-bar") : null;
      if (bar) { bar.setAttribute("aria-expanded", "false"); }
    }
  }

  function bindAtlas() {
    var atlas = document.getElementById("atlas");
    if (!atlas) { return; }
    var toast = document.getElementById("toast");
    var brk = document.getElementById("brk");
    var last = {};
    var flashTimer = null;

    layoutAtlas();
    // layoutAtlas() finds the stage by id every call, so one listener keeps
    // working across a refresh that replaced the stage it first ran against.
    once("atlas-resize", function () { window.addEventListener("resize", layoutAtlas); });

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
      return {x: clientX - r.left, y: clientY - r.top};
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
    // the spoke to the door under the pointer (or focus) lights up with it
    function litSpoke(door, on) {
      var stage = closest(door, ".atlas-stage");
      var i = door.style.getPropertyValue("--i");
      var spoke = stage && stage.querySelector('.spoke[data-i="' + i.trim() + '"]');
      if (spoke) { if (on) { spoke.classList.add("lit"); } else { spoke.classList.remove("lit"); } }
    }
    atlas.addEventListener("pointerover", function (e) { var d = closest(e.target, ".dest"); if (d) { litSpoke(d, true); } });
    atlas.addEventListener("pointerout", function (e) { var d = closest(e.target, ".dest"); if (d && !d.contains(e.relatedTarget)) { litSpoke(d, false); } });
    atlas.addEventListener("focusout", function (e) { var d = closest(e.target, ".dest"); if (d) { litSpoke(d, false); } });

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
    once("atlas-escape", function () {
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") { closeOverlays(); }
      });
    });
    // keyboard: focusing a door points the needle at it
    atlas.addEventListener("focusin", function (e) {
      var door = closest(e.target, ".dest");
      var stage = activeStage();
      if (door && stage) { point(stage, parseFloat(door.getAttribute("data-angle"))); litSpoke(door, true); }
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
      once("qb-escape", function () {
        document.addEventListener("keydown", function (e) {
          if (e.key !== "Escape") { return; }
          var open = document.getElementById("qb-panel");
          var tab = document.getElementById("qb-pill");
          if (!open || open.hidden) { return; }
          open.hidden = true;
          if (tab) { tab.setAttribute("aria-expanded", "false"); tab.focus(); }
        });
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
      once("hashchange", function () { window.addEventListener("hashchange", bindTabsFromHash); });
    }
  }

  // ----------------------------------------------------------- refreshing
  /*
   * The page re-reads its snapshots every REFRESH_MS and re-renders through
   * pageMarkup() — the same pure function of (snapshots, now) the first render
   * used — so the age text ticks on its own without any renderer knowing that
   * time passes. Three rules govern a tick, and they are the whole design:
   *
   *   1. Never lose the reader's place. Everything the reader has touched is
   *      captured by a key that is stable across renders (an element's id, or
   *      the id it controls, or its data-tab / data-sheet / filter identity)
   *      and put back afterwards. A piece of open state with NO such key means
   *      the tick is skipped while it is open, rather than silently closed.
   *   2. Never interrupt an interaction. A tick is skipped while the pointer
   *      is down, while focus sits in a control, and while the tab is hidden —
   *      a background tab stops polling entirely and resumes on visibilitychange.
   *   3. Never show stale data as fresh. A tick whose fetch fails, or whose
   *      snapshot no longer parses, leaves the last good render exactly where
   *      it is and says so in the live indicator — which reports the PAGE'S
   *      POLLING, never the data's age. The freshness banner remains the one
   *      and only statement about how old the snapshot is.
   *
   * No spinner, no flash: a silent swap is correct, under reduced motion and
   * otherwise. With no timers, or with `data-refresh="off"` on the body, none
   * of this runs and the page is exactly what it was before D-153.
   */

  var LIVE_ID = "live-refresh";
  var LIVE_PREFIX = "auto-refresh · ";

  /** Controls whose focus means the reader is mid-interaction. */
  var INTERACTIVE = {INPUT: true, TEXTAREA: true, BUTTON: true, SELECT: true};

  /**
   * Elements whose open/closed state is the reader's place on the page.
   *
   * This list is the backstop, NOT the rule. The rule is that anything an
   * `aria-controls` points at is reader state, whatever it is called — the
   * Data page's asset-class bars open a `.ac-body`, the scoreboard a
   * `.row-body`, and a list of class names would have to grow with every page
   * or silently stop restoring one. Only what no control names needs to be
   * here.
   */
  var STATEFUL_CLASSES = ["row-body", "tabpanel", "sheet-body", "sheet", "scrim",
    "qb-panel", "brk", "sb-row", "score", "dest", "filters"];

  /** Elements whose visible text is behaviour, not render output. */
  var TEXT_KEEP = ["dial-open"];

  var refresh = {
    page: null, host: null, names: null, files: null,
    poll: null, clock: null,
    lastOkMs: null, failed: false, paused: false, pointerDown: false
  };

  function hasClass(el, name) {
    var classes = (el.getAttribute && el.getAttribute("class")) || "";
    return (" " + classes + " ").indexOf(" " + name + " ") !== -1;
  }

  function setClass(el, name, on) {
    var classes = ((el.getAttribute("class") || "").split(/\s+/)).filter(function (c) {
      return c !== "" && c !== name;
    });
    if (on) { classes.push(name); }
    el.setAttribute("class", classes.join(" "));
  }

  function anyClass(el, names) {
    for (var i = 0; i < names.length; i++) { if (hasClass(el, names[i])) { return true; } }
    return false;
  }

  function attr(el, name) {
    var value = el.getAttribute(name);
    return value === undefined ? null : value;
  }

  function stateful(el, controlled) {
    if (attr(el, "aria-expanded") !== null
      || attr(el, "aria-selected") !== null
      || attr(el, "aria-pressed") !== null) { return true; }
    var id = attr(el, "id");
    if (id && controlled && controlled[id] === true) { return true; }
    return anyClass(el, STATEFUL_CLASSES);
  }

  /** Every id some control on this page opens. See STATEFUL_CLASSES. */
  function controlledIds(root) {
    var ids = {};
    eachElement(root, function (el) {
      var controls = attr(el, "aria-controls");
      if (controls) { ids[controls] = true; }
    });
    return ids;
  }

  /** The first `aria-controls` anywhere below this element, or "". */
  function firstControls(el) {
    var kids = el.children || [];
    for (var i = 0; i < kids.length; i++) {
      var controls = attr(kids[i], "aria-controls");
      if (controls) { return controls; }
      var deeper = firstControls(kids[i]);
      if (deeper) { return deeper; }
    }
    return "";
  }

  /**
   * The key an element keeps across a re-render.
   *
   * An id is best, and an `aria-controls` value IS an id, so a disclosure
   * button is keyed by the body it opens and the row around it by the button
   * it contains. What is left is keyed by what it shows: a tab by its panel, a
   * sheet body by its kind, a filter chip by its group and value, an Atlas door
   * by its destination — scoped to its stage, because the desktop and phone
   * compositions both draw the same seven doors.
   *
   * "" means the element cannot be put back. Rule 1 turns that into a skipped
   * tick rather than a silently closed panel.
   */
  function stateKey(el, ctx) {
    var id = attr(el, "id");
    if (id) { return "#" + id; }
    // the class comes along because two different controls can open the same
    // panel — on the phone the scoreboard bar and the dial's chevron both name
    // the sheet, and they do not share a pressed state
    var controls = attr(el, "aria-controls");
    if (controls) { return "@" + controls + ":" + (attr(el, "class") || ""); }
    var dest = attr(el, "data-dest");
    if (dest !== null) { return "dest:" + ctx.stage + ":" + dest; }
    var key = attr(el, "data-key");
    if (key !== null) {
      return "filter:" + ctx.list + ":" + key + ":" + (attr(el, "data-val") || "");
    }
    var tab = attr(el, "data-tab");
    if (tab !== null) { return "tab:" + tab + ":" + (attr(el, "class") || ""); }
    var sheet = attr(el, "data-sheet");
    if (sheet !== null) { return "sheet:" + sheet + ":" + (attr(el, "class") || ""); }
    var owned = firstControls(el);
    if (owned) { return "owns:" + owned; }
    return "";
  }

  /**
   * Walk the rendered markup, carrying what a key may need from above it: the
   * enclosing filter group's list, and the Atlas stage a door belongs to.
   */
  function eachElement(el, fn, ctx) {
    if (!el || el.nodeType !== 1) { return; }
    var here = ctx || {list: "", stage: ""};
    if (hasClass(el, "filters")) { here = {list: attr(el, "data-list") || "", stage: here.stage}; }
    if (hasClass(el, "atlas-stage")) { here = {list: here.list, stage: attr(el, "id") || ""}; }
    fn(el, here);
    var kids = el.children || [];
    for (var i = 0; i < kids.length; i++) { eachElement(kids[i], fn, here); }
  }

  /** Is this element open — i.e. is the reader using it right now? */
  function inUse(el) {
    if (attr(el, "aria-expanded") === "true") { return true; }
    if (hasClass(el, "open") || hasClass(el, "on")) { return true; }
    if (el.hidden === true) { return false; }
    return anyClass(el, ["row-body", "tabpanel", "sheet-body", "sheet", "brk", "qb-panel"]);
  }

  /**
   * Everything the reader has done to the markup, keyed for the next render.
   *
   * Deliberately NOT captured: the needle's angle and the hover lighting, which
   * are pointer state that the next pointer move replaces anyway.
   */
  function captureState(root, doc) {
    var state = {items: {}, texts: {}, values: {}, logs: {}, scrolls: {},
      focus: "", scrollX: 0, scrollY: 0, unkeyed: 0};
    var controlled = controlledIds(root);
    eachElement(root, function (el, ctx) {
      var key = stateKey(el, ctx);
      if (key === "") {
        if (inUse(el) && stateful(el, controlled)) { state.unkeyed += 1; }
        return;
      }
      if (stateful(el, controlled)) {
        state.items[key] = {
          expanded: attr(el, "aria-expanded"),
          selected: attr(el, "aria-selected"),
          pressed: attr(el, "aria-pressed"),
          sheet: attr(el, "data-sheet"),
          label: attr(el, "aria-label"),
          hidden: el.hidden === true,
          open: hasClass(el, "open"),
          on: hasClass(el, "on")
        };
      }
      if (anyClass(el, TEXT_KEEP)) { state.texts[key] = el.textContent; }
      if (attr(el, "id") === "sheet-title") { state.texts[key] = el.textContent; }
      var tag = String(el.tagName || "").toUpperCase();
      if ((tag === "INPUT" || tag === "TEXTAREA") && attr(el, "id")) {
        state.values[attr(el, "id")] = el.value;
      }
      if (hasClass(el, "qb-log") && attr(el, "id")) {
        state.logs[attr(el, "id")] = readLog(el);
      }
      if (attr(el, "id") && el.scrollTop) { state.scrolls[attr(el, "id")] = el.scrollTop; }
    });
    if (doc && doc.activeElement && attr(doc.activeElement, "id")) {
      state.focus = attr(doc.activeElement, "id");
    }
    state.scrollX = scrollOf("scrollX");
    state.scrollY = scrollOf("scrollY");
    return state;
  }

  /** The Quantbot's conversation, as text — never as markup. */
  function readLog(log) {
    var out = {messages: [], scrollTop: log.scrollTop || 0};
    var kids = log.children || [];
    for (var i = 0; i < kids.length; i++) {
      out.messages.push({cls: attr(kids[i], "class") || "", text: kids[i].textContent});
    }
    return out;
  }

  function scrollOf(name) {
    if (typeof window === "undefined" || !window) { return 0; }
    return typeof window[name] === "number" ? window[name] : 0;
  }

  /** Put the reader back where they were. The inverse of captureState. */
  function restoreState(root, state, doc) {
    if (!state) { return; }
    var groups = [];
    eachElement(root, function (el, ctx) {
      var key = stateKey(el, ctx);
      if (key === "") { return; }
      if (hasClass(el, "filters")) { groups.push(el); }
      var item = state.items[key];
      if (item) {
        if (item.expanded !== null) { el.setAttribute("aria-expanded", item.expanded); }
        if (item.selected !== null) { el.setAttribute("aria-selected", item.selected); }
        if (item.pressed !== null) { el.setAttribute("aria-pressed", item.pressed); }
        if (item.sheet !== null && attr(el, "data-sheet") !== null) {
          el.setAttribute("data-sheet", item.sheet);
        }
        if (item.label !== null && attr(el, "aria-label") !== null) {
          el.setAttribute("aria-label", item.label);
        }
        el.hidden = item.hidden;
        setClass(el, "open", item.open);
        setClass(el, "on", item.on);
        if (item.on && hasClass(el, "dest")) { showSub(el); }
      }
      if (Object.prototype.hasOwnProperty.call(state.texts, key)) {
        el.textContent = state.texts[key];
      }
      var id = attr(el, "id");
      if (!id) { return; }
      if (Object.prototype.hasOwnProperty.call(state.values, id)) { el.value = state.values[id]; }
      if (Object.prototype.hasOwnProperty.call(state.logs, id)) { writeLog(el, state.logs[id]); }
      if (Object.prototype.hasOwnProperty.call(state.scrolls, id)) {
        el.scrollTop = state.scrolls[id];
      }
    });
    // A filter group's chips are restored above; which rows that hides is
    // derived, so it is recomputed rather than remembered.
    groups.forEach(function (group) {
      try { applyFilters(group); } catch (e) { /* a group with no list is a no-op */ }
    });
    if (state.focus && doc && typeof doc.getElementById === "function") {
      var focusEl = doc.getElementById(state.focus);
      if (focusEl && typeof focusEl.focus === "function") { focusEl.focus(); }
    }
    if (typeof window !== "undefined" && window && typeof window.scrollTo === "function") {
      window.scrollTo(state.scrollX, state.scrollY);
    }
  }

  /**
   * A refresh is not a first load, so it must not replay the arrival (D-147).
   *
   * The CSS gives the Atlas, its stages, the doors and the hero map a one-shot
   * entrance — `reveal`, and `door-in` staggered 50ms per door — and gives the
   * breakdown, the sheet and the Quantbot panel a `pop` when they appear. All
   * of that is keyed to the element existing, so a re-render replays it: the
   * doors would fly in every thirty seconds. Since the CSS cannot know a swap
   * from an arrival, the swap says so here, inline, on the markup it just put
   * in place. A panel that is still closed keeps its pop, because the reader
   * has not seen it yet and it should play when they open it.
   *
   * The decorative loops (the breathing ring and stars) are left alone; under
   * prefers-reduced-motion the stylesheet has already switched them off.
   */
  var ENTRANCE_CLASSES = ["atlas", "atlas-stage", "dest", "arena-map"];
  var POP_CLASSES = ["brk", "sheet", "qb-panel"];

  function quietEntrances(root) {
    eachElement(root, function (el) {
      if (!el.style) { return; }
      if (anyClass(el, ENTRANCE_CLASSES) || (anyClass(el, POP_CLASSES) && el.hidden !== true)) {
        el.style.animation = "none";
      }
    });
  }

  /** A selected door on the phone shows its line; mirrors the click handler. */
  function showSub(door) {
    var kids = door.children || [];
    for (var i = 0; i < kids.length; i++) {
      if (hasClass(kids[i], "sub")) { kids[i].hidden = false; }
    }
  }

  /** Re-create the Quantbot's messages from text. No markup is ever replayed. */
  function writeLog(log, saved) {
    if (!saved || !saved.messages.length || !log.ownerDocument) { return; }
    var doc = log.ownerDocument;
    saved.messages.forEach(function (message) {
      var node = doc.createElement("div");
      node.className = message.cls;
      node.textContent = message.text;
      log.appendChild(node);
    });
    log.scrollTop = saved.scrollTop;
  }

  /**
   * Why this tick must not happen, or "" if it may.
   *
   * Returned as a reason rather than a boolean because the live indicator
   * says something different for "the reader is busy" than for "hidden tab".
   */
  function refreshBlockedBy(doc, pointerDown, root) {
    if (!doc) { return "document"; }
    if (doc.hidden === true) { return "hidden"; }
    if (pointerDown === true) { return "pointer"; }
    var el = doc.activeElement;
    while (el && el.nodeType === 1) {
      if (INTERACTIVE[String(el.tagName || "").toUpperCase()] === true) { return "focus"; }
      el = el.parentNode;
    }
    if (root && captureState(root, doc).unkeyed > 0) { return "unrestorable"; }
    return "";
  }

  /**
   * Did this tick fail? A file that was readable and no longer parses is a
   * failure; a file that has been absent all along is not (load() answers null
   * for both, and the difference is what the previous good read saw).
   */
  function tickFailed(previous, next, names) {
    if (!next || !names || !names.length) { return true; }
    var readable = false;
    for (var i = 0; i < names.length; i++) {
      var name = names[i];
      var now = next[name];
      var before = previous ? previous[name] : undefined;
      if (now !== null && now !== undefined) { readable = true; }
      if (before !== null && before !== undefined && (now === null || now === undefined)) {
        return true;
      }
    }
    return !readable;
  }

  function ago(seconds) {
    var s = Math.max(0, Math.round(seconds || 0));
    if (s < 5) { return "just now"; }
    if (s < 60) { return s + "s ago"; }
    var m = Math.round(s / 60);
    if (m < 60) { return m + "m ago"; }
    return Math.round(m / 60) + "h ago";
  }

  /**
   * What the live indicator says. It is about this page's polling and nothing
   * else — never about how old the snapshot is, which is the freshness
   * banner's job and is rendered from the snapshot itself.
   */
  function liveText(state) {
    var mode = state && state.mode;
    if (mode === "failed") {
      return LIVE_PREFIX + "refresh failed — showing the last good snapshot";
    }
    if (mode === "paused") { return LIVE_PREFIX + "paused while you are using the page"; }
    var age = ago(state && state.ageSeconds);
    return LIVE_PREFIX + "live · " + (age === "just now" ? "just updated" : "updated " + age);
  }

  /** The indicator lives OUTSIDE #app, so a re-render never removes it. */
  function liveNode(doc) {
    var el = doc.getElementById(LIVE_ID);
    if (el) { return el; }
    var host = doc.getElementById("app");
    if (!host || !host.parentNode) { return null; }
    el = doc.createElement("p");
    el.id = LIVE_ID;
    el.className = "footnote live-refresh";
    host.parentNode.appendChild(el);
    return el;
  }

  function paintLive() {
    if (typeof document === "undefined") { return; }
    var el = liveNode(document);
    if (!el) { return; }
    var mode = refresh.failed ? "failed" : (refresh.paused ? "paused" : "live");
    var age = refresh.lastOkMs === null ? 0 : (Date.now() - refresh.lastOkMs) / 1000;
    el.setAttribute("data-refresh-state", mode);
    el.textContent = liveText({mode: refresh.failed ? "failed" : (refresh.paused ? "paused" : "ok"),
      ageSeconds: age});
  }

  /** One tick: fetch, decide, and either swap the markup or say why not. */
  function refreshTick() {
    if (!refresh.host) { return; }
    var blocked = refreshBlockedBy(document, refresh.pointerDown, refresh.host);
    if (blocked !== "") {
      refresh.paused = (blocked !== "hidden");
      paintLive();
      return;
    }
    loadAll(refresh.names).then(function (files) {
      if (tickFailed(refresh.files, files, refresh.names)) {
        refresh.failed = true;
        paintLive();
        return;
      }
      // The fetch was asynchronous: the reader may have started something
      // while it was in flight, so the interaction rules are asked again.
      if (refreshBlockedBy(document, refresh.pointerDown, refresh.host) !== "") {
        refresh.paused = true;
        paintLive();
        return;
      }
      var state = captureState(refresh.host, document);
      var markup = pageMarkup(refresh.page, files, new Date().toISOString());
      refresh.host.innerHTML = markup;
      // Putting the reader back is best-effort: if it throws, the data on
      // screen is still fresh and correct, so the tick is still a success —
      // the loss is the reader's place, not the truth of the page.
      try {
        restoreState(refresh.host, state, document);
        quietEntrances(refresh.host);
      } catch (e) { /* the new markup stands, in its default state */ }
      try { bind(refresh.page, refresh.host); } catch (e) { /* the markup stands */ }
      refresh.files = files;
      refresh.failed = false;
      refresh.paused = false;
      refresh.lastOkMs = Date.now();
      paintLive();
    }).catch(function () {
      refresh.failed = true;
      paintLive();
    });
  }

  function stopTimers() {
    if (refresh.poll !== null) { clearInterval(refresh.poll); refresh.poll = null; }
    if (refresh.clock !== null) { clearInterval(refresh.clock); refresh.clock = null; }
  }

  function startTimers() {
    stopTimers();
    refresh.poll = setInterval(refreshTick, REFRESH_MS);
    // the indicator's own clock: text only, no motion, and it stops with the tab
    refresh.clock = setInterval(paintLive, 1000);
  }

  /**
   * Start the loop. Absent timers, or `data-refresh="off"` on the body, and
   * nothing here happens at all — no indicator, no listeners, no ticks.
   */
  function startRefresh(page, host, names, files) {
    if (typeof setInterval !== "function" || typeof clearInterval !== "function") { return; }
    if (document.body && document.body.getAttribute("data-refresh") === "off") { return; }
    refresh.page = page;
    refresh.host = host;
    refresh.names = names;
    refresh.files = files;
    refresh.lastOkMs = Date.now();
    document.addEventListener("pointerdown", function () { refresh.pointerDown = true; }, true);
    document.addEventListener("pointerup", function () { refresh.pointerDown = false; }, true);
    document.addEventListener("pointercancel", function () { refresh.pointerDown = false; }, true);
    document.addEventListener("visibilitychange", function () {
      if (document.hidden === true) {
        stopTimers();   // a background tab does not poll
      } else {
        startTimers();
        refreshTick();  // and catches up the moment it comes back
      }
    });
    if (document.hidden !== true) { startTimers(); }
    paintLive();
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
      try { startRefresh(page, host, names, files); } catch (e) { /* so is refreshing */ }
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
    pageMarkup: pageMarkup,
    // the refresh loop's decidable parts, so the suite can drive each rule
    // directly instead of inferring it from a rendered page
    REFRESH_MS: REFRESH_MS,
    LIVE_ID: LIVE_ID,
    captureState: captureState,
    restoreState: restoreState,
    refreshBlockedBy: refreshBlockedBy,
    tickFailed: tickFailed,
    liveText: liveText,
    quietEntrances: quietEntrances
  };
  if (inNode) { module.exports = api; }
  globalThis.CapitolBoot = api;
}());
