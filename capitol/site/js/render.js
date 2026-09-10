/* The Capitol — renderers.
 *
 * Every function takes a view-model and returns an HTML STRING. No DOM APIs,
 * no side effects: boot.js is the only file that touches the document. That
 * keeps the entire rendered surface reachable from a node-run test with no
 * browser, which is how tests/capitol_site asserts things like "the all-empty
 * world still produces a complete page".
 *
 * Two rules are enforced here rather than trusted:
 *   - every value that reaches markup goes through VM.esc();
 *   - "empty" and "unavailable" render through DIFFERENT branches with
 *     different classes, glyphs, words and colours. They are different facts.
 */
(function (root, factory) {
  var req = (typeof require !== "undefined" && typeof module !== "undefined");
  var VM = req ? require("./viewmodel.js") : root.CapitolVM;
  var MAP = req ? require("./arenamap.js") : root.CapitolMap;
  var api = factory(VM, MAP);
  if (typeof module !== "undefined" && module.exports) { module.exports = api; }
  root.CapitolRender = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (VM, MAP) {
  "use strict";

  var RULES = VM.RULES;
  var esc = VM.esc;
  var MISSING = VM.MISSING;

  function chip(tone, label) {
    return '<span class="chip chip--' + esc(tone) + '">' + esc(label) + "</span>";
  }

  /** A term of art with its one-clause plain-language explanation attached. */
  function term(name) {
    var plain = RULES.glossary[name];
    if (!plain) { return "<dfn>" + esc(name) + "</dfn>"; }
    return '<span class="term"><dfn title="' + esc(plain) + '">' + esc(name)
      + '</dfn><span class="term-plain"> — ' + esc(plain) + "</span></span>";
  }

  function glossaryList() {
    var keys = Object.keys(RULES.glossary);
    var items = keys.map(function (k) {
      return "<dt>" + esc(k) + "</dt><dd>" + esc(RULES.glossary[k]) + "</dd>";
    });
    return '<dl class="glossary">' + items.join("") + "</dl>";
  }

  // -------------------------------------------------------- snapshot age

  function freshnessBanner(fresh) {
    return '<div class="freshness freshness--' + esc(fresh.tone) + '" data-tone="' + esc(fresh.tone)
      + '" role="status">'
      + '<span class="freshness-label">' + esc(fresh.label) + "</span>"
      + '<span class="freshness-age">snapshot ' + esc(fresh.age_text) + "</span>"
      + '<span class="freshness-detail">' + esc(fresh.detail) + "</span>"
      + "</div>";
  }

  // ------------------------------------------------- empty vs unavailable

  /**
   * The honesty fork. `empty` gets the awaiting treatment (a milestone, a
   * hollow ring). `unavailable`/`unknown` get the could-not-read treatment
   * (a barred glyph, a hatched panel, and the reason). Neither can be
   * mistaken for the other, and neither can be mistaken for all-clear.
   */
  function stateBlock(state, note, milestone) {
    var p = VM.statusPresentation(state);
    if (state === "live") { return ""; }
    var isEmpty = (state === "empty");
    var kind = isEmpty ? "empty" : "unavailable";
    var parts = [];
    parts.push('<div class="state state--' + kind + '" data-state="' + esc(state) + '">');
    parts.push('<span class="state-glyph" aria-hidden="true">' + esc(p.glyph) + "</span>");
    parts.push('<span class="state-label">' + esc(p.label) + "</span>");
    parts.push('<p class="state-plain">' + esc(p.plain) + "</p>");
    if (isEmpty) {
      var m = milestone && milestone !== MISSING ? milestone : (note || "");
      parts.push('<p class="state-milestone"><span class="state-key">Awaiting:</span> '
        + esc(m === "" ? MISSING : m) + "</p>");
    } else {
      parts.push('<p class="state-reason"><span class="state-key">Reason given:</span> '
        + esc(note === "" || note === undefined ? MISSING : note) + "</p>");
      parts.push('<p class="state-warning">Nothing on this panel is known. Do not read this as '
        + "an all-clear, and do not read it as &ldquo;nothing has happened yet&rdquo;.</p>");
    }
    parts.push("</div>");
    return parts.join("");
  }

  /**
   * The state the contract says cannot happen: a file that declares itself
   * `live` (real records present) and carries none. It is neither "awaiting"
   * nor "could not read" — it is a snapshot disagreeing with itself, and the
   * one thing it must never be is a silently blank section.
   */
  function liveButEmpty(state, rowCount, what) {
    if (state !== "live" || rowCount > 0) { return ""; }
    return '<div class="state state--inconsistent" data-state="live-but-empty">'
      + '<span class="state-glyph" aria-hidden="true">!</span>'
      + '<span class="state-label">SNAPSHOT DISAGREES WITH ITSELF</span>'
      + '<p class="state-plain">This file reports <code>status: "live"</code>, which means real '
      + "records were read, and then contains no " + esc(what) + ". Something is wrong with the "
      + "export — do not read the blank space as either an all-clear or an empty season.</p>"
      + "</div>";
  }

  function section(id, title, sub, inner) {
    return '<section class="panel" id="' + esc(id) + '">'
      + '<header class="panel-head"><h2>' + esc(title) + "</h2>"
      + (sub ? '<p class="panel-sub">' + esc(sub) + "</p>" : "")
      + "</header>" + inner + "</section>";
  }

  // --------------------------------------------------------------- cockpit

  function ringSvg(fraction, tone) {
    var r = 34;
    var c = 2 * Math.PI * r;
    var f = (fraction === null || fraction === undefined) ? 0 : fraction;
    var dash = Math.round(c * f * 100) / 100;
    return '<svg class="clock-ring clock-ring--' + esc(tone) + '" viewBox="0 0 88 88" '
      + 'role="img" aria-label="progress ring">'
      + '<circle class="ring-track" cx="44" cy="44" r="' + r + '"/>'
      + (fraction === null || fraction === undefined
        ? '<circle class="ring-unknown" cx="44" cy="44" r="' + r + '"/>'
        : '<circle class="ring-value" cx="44" cy="44" r="' + r
          + '" stroke-dasharray="' + dash + " " + (Math.round(c * 100) / 100 - dash)
          + '" transform="rotate(-90 44 44)"/>')
      + "</svg>";
  }

  function meterSvg(fraction, tone) {
    var f = (fraction === null || fraction === undefined) ? null : Math.max(0, Math.min(1, fraction));
    return '<div class="meter meter--' + esc(tone) + '">'
      + (f === null
        ? '<span class="meter-unknown">' + esc(MISSING) + "</span>"
        : '<span class="meter-fill" style="width:' + (Math.round(f * 1000) / 10) + '%"></span>')
      + "</div>";
  }

  function tileHtml(t) {
    var lines = t.lines.map(function (l) {
      return '<div class="kv"><span class="k">' + esc(l.k) + '</span><span class="v">'
        + esc(l.v) + "</span></div>";
    }).join("");
    var extra = "";
    if (t.id === "clock") { extra = ringSvg(t.fraction, t.tone); }
    if (t.id === "spend") { extra = meterSvg(t.fraction === undefined ? null : t.fraction, t.tone); }
    var plain = t.gate_plain
      ? '<p class="tile-plain">' + esc(t.gate_plain) + "</p>"
      : (t.id === "trials" ? '<p class="tile-plain">' + esc(RULES.glossary["N (the sacred N)"])
        + "</p>" : "");
    if (t.id === "clock" && !t.gate_plain) {
      plain = '<p class="tile-plain">' + esc(RULES.glossary["72h clock"]) + "</p>";
    }
    return '<article class="tile tile--' + esc(t.tone) + '" data-tile="' + esc(t.id)
      + '" data-state="' + esc(t.state) + '">'
      + '<h3 class="tile-title">' + esc(t.title) + "</h3>"
      + '<p class="tile-headline">' + esc(t.headline) + "</p>"
      + extra
      + '<div class="tile-lines">' + lines + "</div>"
      + plain
      + stateBlock(t.state, t.note, t.milestone || "")
      + "</article>";
  }

  function cockpitStrip(tiles) {
    return section("cockpit", "Cockpit", "Is the machine healthy, and what needs a human today.",
      '<div class="tiles">' + tiles.map(tileHtml).join("") + "</div>"
      + '<p class="footnote">Each tile is built from one snapshot file in isolation: a source that '
      + "cannot be read blanks its own tile and nothing else.</p>");
  }

  // ------------------------------------------------------------ arena map

  function arenaSection(mapVM) {
    var inner = [];
    if (mapVM.readable) {
      inner.push('<div class="map-frame">' + MAP.svg(mapVM) + "</div>");
    }
    inner.push(stateBlock(mapVM.state, mapVM.note, ""));
    inner.push('<div class="legend">'
      + '<span class="legend-item"><span class="swatch swatch--filled"></span>filled — '
      + esc(RULES.dots.filled.plain) + "</span>"
      + '<span class="legend-item"><span class="swatch swatch--hollow"></span>hollow — '
      + esc(RULES.dots.hollow.plain) + "</span>"
      + '<span class="legend-item"><span class="swatch swatch--accent"></span>accent — '
      + esc(RULES.dots.accent.plain) + "</span>"
      + "</div>");
    inner.push('<p class="footnote">The Cornucopia at the centre is the recorded tape — one mote '
      + "per clean recording day-feed. The ring is the platform&rsquo;s organs; each is a link. "
      + "A mostly hollow map is a season about to start, not a broken page.</p>");
    inner.push(MAP.legendHtml(mapVM));
    return section("arena-map", "The Arena Map", "The season, as one picture.", inner.join(""));
  }

  // -------------------------------------------------------------- tributes

  function tributeCard(c) {
    var kills = c.kill_criteria.length
      ? c.kill_criteria.map(function (k) {
        return '<div class="kv"><span class="k">' + esc(k.k) + '</span><span class="v">'
          + esc(k.v) + "</span></div>";
      }).join("")
      : '<p class="none">' + esc(MISSING) + " no kill criteria present in the snapshot</p>";
    var mech = c.mechanism_present
      ? '<blockquote class="mechanism">' + esc(c.mechanism) + "</blockquote>"
      : '<p class="mechanism mechanism--absent">' + esc(MISSING)
        + " no mechanism paragraph in the snapshot. A tribute cannot be admitted without one.</p>";
    return '<article class="card" data-tribute="' + esc(c.id) + '">'
      + '<header class="card-head"><h3>' + esc(c.name) + "</h3>"
      + chip("neutral", c.status) + "</header>"
      + '<p class="card-meta">' + esc(c.family) + " · district " + esc(c.district)
      + " · horizon " + esc(c.horizon) + " · predicted sign " + esc(c.predicted_sign) + "</p>"
      + '<h4 class="card-sub">Mechanism — the reason the edge should exist, written before any '
      + "backtest, verbatim</h4>" + mech
      + '<h4 class="card-sub">Kill criteria — ' + esc(RULES.glossary["kill criteria"]) + "</h4>"
      + '<div class="kvs">' + kills + "</div>"
      + '<div class="kvs card-foot">'
      + '<div class="kv"><span class="k">holdout period</span><span class="v">'
      + esc(c.holdout_period) + "</span></div>"
      + '<div class="kv"><span class="k">trials at entry</span><span class="v">'
      + esc(c.trials_at_entry) + "</span></div>"
      + '<div class="kv"><span class="k">manifest</span><span class="v">'
      + esc(c.manifest_path) + "</span></div>"
      + "</div>"
      + '<p class="footnote">holdout period — ' + esc(RULES.glossary.holdout) + "</p>"
      + "</article>";
  }

  function tributesSection(vm) {
    var inner = vm.cards.length
      ? '<div class="cards">' + vm.cards.map(tributeCard).join("") + "</div>"
      : "";
    return section("tributes", "Tribute dossiers",
      "One card per registered strategy: its mechanism verbatim, its pre-registered kill criteria, "
      + "its status.",
      inner + liveButEmpty(vm.state, vm.cards.length, "tributes")
      + stateBlock(vm.state, vm.note, vm.milestone));
  }

  // ----------------------------------------------------------- calibration

  function calibrationSection(vm) {
    var body = vm.symbols.map(function (s) {
      var rows = s.fields.map(function (f) {
        return "<tr>"
          + '<th scope="row">' + esc(f.field) + "</th>"
          + "<td>" + esc(f.guess) + "</td>"
          + "<td>" + esc(f.measured) + "</td>"
          + "<td>" + esc(f.applied) + "</td>"
          + "<td>" + chip(f.chip.tone, f.chip.label)
          + '<span class="chip-plain">' + esc(f.chip.plain) + "</span></td>"
          + '<td class="reason">' + esc(f.reason) + "</td>"
          + "</tr>";
      }).join("");
      return '<div class="symbol-block"><h3>' + esc(s.symbol) + "</h3>"
        + '<div class="table-scroll"><table class="trail">'
        + "<thead><tr><th>cost field</th><th>guess</th><th>measured</th><th>applied</th>"
        + "<th>decision</th><th>why</th></tr></thead><tbody>" + rows + "</tbody></table></div>"
        + "</div>";
    }).join("");
    return section("calibration", "The calibration decision trail",
      "Every cost parameter: what we guessed before looking, what the recorded data measured, and "
      + "what actually ships — with the reason each decision went the way it did.",
      '<p class="lede">The rule is one-directional: a cost may always be made harsher, but making '
      + "it gentler than the number written down in advance takes a written, dated amendment. "
      + "That is why some measurements sit here measured but unused.</p>"
      + body + liveButEmpty(vm.state, vm.symbols.length, "symbols")
      + stateBlock(vm.state, vm.note, ""));
  }

  // --------------------------------------------------------------- fillsim

  function fillsimSection(vm) {
    var rows = vm.symbols.map(function (s) {
      var bar = s.clean_fraction === null
        ? '<span class="bar-unknown">' + esc(MISSING) + "</span>"
        : '<span class="bar"><span class="bar-fill" style="width:'
          + (Math.round(s.clean_fraction * 1000) / 10) + '%"></span></span>';
      return '<article class="fs-row fs-row--' + esc(s.verdict_tone) + '">'
        + '<h3 class="fs-symbol">' + esc(s.symbol) + " " + chip(s.verdict_tone, s.verdict) + "</h3>"
        + '<p class="fs-plain">' + esc(s.verdict_plain) + "</p>"
        + '<div class="fs-clean"><span class="k">orders scoreable against a book that could have '
        + 'existed</span>' + bar + '<span class="v">' + esc(s.clean) + " of " + esc(s.sweeps)
        + " (" + esc(s.clean_pct) + ")</span></div>"
        + '<div class="kvs">'
        + '<div class="kv"><span class="k">median optimism</span><span class="v">'
        + esc(s.median_optimism_bps) + " bps</span></div>"
        + '<div class="kv"><span class="k">mean optimism</span><span class="v">'
        + esc(s.mean_optimism_bps) + " bps</span></div>"
        + '<div class="kv"><span class="k">orders filled better than reality</span>'
        + '<span class="v">' + esc(s.pct_optimistic) + "</span></div>"
        + "</div></article>";
    }).join("");
    return section("fillsim", "Does the fill simulator tell the truth?",
      "The simulator was replayed against real recorded trades — orders the market already ran.",
      '<p class="lede">' + term("optimism (bps)") + " A positive number means the simulator "
      + "filled better than the venue actually did, which flatters every backtest that uses it. "
      + "The bar below is the " + term("clean sample")
      + " — where it is short, the verdict is NOT VALIDATABLE, because a claim from six orders "
      + "is not a measurement.</p>"
      + '<div class="fs-rows">' + rows + "</div>"
      + '<h3>Root cause, in plain words</h3><p class="root-cause">' + esc(vm.root_cause) + "</p>"
      + '<p class="footnote">Full report: ' + esc(vm.report_path) + "</p>"
      + liveButEmpty(vm.state, vm.symbols.length, "symbols")
      + stateBlock(vm.state, vm.note, ""));
  }

  // ------------------------------------------------------------ safeguards

  function safeguardsSection(vm) {
    var suites = vm.suites.map(function (s) {
      return "<tr>"
        + '<th scope="row">' + esc(s.name) + "</th>"
        + "<td>" + chip(s.chip.tone, s.chip.label) + "</td>"
        + "<td>" + esc(s.source) + "</td></tr>";
    }).join("");
    var findings = vm.findings.map(function (f) {
      return '<tr class="finding finding--' + esc(f.chip.tone) + '">'
        + '<th scope="row">' + esc(f.id) + "</th>"
        + "<td>" + esc(f.title) + "</td>"
        + "<td>" + esc(f.severity) + "</td>"
        + "<td>" + chip(f.chip.tone, f.chip.label) + "</td>"
        + "<td>" + esc(f.where) + "</td>"
        + "<td>" + esc(f.closed_by) + "</td></tr>";
    }).join("");
    return section("safeguards", "The safeguard board",
      "The guards that are supposed to make this platform hard to fool — and the findings from "
      + "deliberately trying to fool it.",
      '<h3>Suites</h3><div class="table-scroll"><table class="board">'
      + "<thead><tr><th>suite</th><th>state</th><th>source</th></tr></thead><tbody>"
      + suites + "</tbody></table></div>"
      + '<h3>Red-team findings register</h3><div class="table-scroll"><table class="board">'
      + "<thead><tr><th>id</th><th>finding</th><th>severity</th><th>state</th><th>where</th>"
      + "<th>closed by</th></tr></thead><tbody>" + findings + "</tbody></table></div>"
      + liveButEmpty(vm.state, vm.suites.length + vm.findings.length, "suites or findings")
      + stateBlock(vm.state, vm.note, ""));
  }

  // ---------------------------------------------------------- empty frames

  function emptyFrameSection(vm) {
    var inner = '<div class="frame frame--' + (vm.lit ? "lit" : "unlit") + '">'
      + '<p class="frame-sub">' + esc(vm.sub) + "</p>"
      + '<p class="frame-milestone"><span class="state-key">Lights when:</span> '
      + esc(vm.milestone) + "</p>"
      + "</div>"
      // A lit source with no view yet is its own honest state: records exist,
      // and this page is not the place they are shown. Rendering the awaiting
      // panel over live records would be a lie in the other direction.
      + (vm.lit
        ? '<p class="frame-live">Records exist for this view now. The full '
          + esc(vm.title) + " is built in a later round; nothing is hidden — it is "
          + "simply not drawn here yet.</p>"
        : stateBlock(vm.state, vm.note, vm.milestone))
      + '<p class="footnote">This view is drawn from <code>' + esc(vm.source)
      + ".json</code>. It stays deliberately blank until a real record fills it: nothing here is "
      + "ever a placeholder number.</p>";
    return section(vm.source + "-frame", vm.title, vm.sub, inner);
  }

  // -------------------------------------------------------------- footers

  function provenanceFooter(metaRaw) {
    var env = VM.envelope(metaRaw, "meta");
    var p = env.provenance;
    var files = Array.isArray(env.data.files) ? env.data.files : [];
    var rows = files.map(function (f) {
      var st = VM.statusPresentation(typeof f.status === "string" ? f.status : "unknown");
      return "<tr>"
        + '<th scope="row">' + esc(VM.text(f.name)) + "</th>"
        + "<td>" + chip(st.tone, st.label) + "</td>"
        + "<td>" + esc(VM.count(f.rows)) + "</td>"
        + "<td>" + esc(VM.text(f.note)) + "</td></tr>";
    }).join("");
    return '<footer class="provenance"><h2>Provenance</h2>'
      + '<div class="kvs">'
      + '<div class="kv"><span class="k">generated</span><span class="v">'
      + esc(VM.text(p.generated_at_utc)) + "</span></div>"
      + '<div class="kv"><span class="k">git sha</span><span class="v">'
      + esc(VM.text(p.git_sha)) + "</span></div>"
      + '<div class="kv"><span class="k">working tree</span><span class="v">'
      + esc(p.git_dirty === true ? "dirty" : (p.git_dirty === false ? "clean" : MISSING))
      + "</span></div>"
      + "</div>"
      + (files.length
        ? '<div class="table-scroll"><table class="board"><thead><tr><th>file</th><th>state</th>'
          + "<th>rows</th><th>note</th></tr></thead><tbody>" + rows + "</tbody></table></div>"
        : stateBlock(env.state, env.note, "The exporter has not written a file inventory yet."))
      + '<p class="footnote">This site is read-only by construction: it has no database client, '
      + "no credentials and no network access beyond its own snapshot files.</p>"
      + "</footer>";
  }


  // ------------------------------------------------- the hero + the health

  /**
   * The landing view: the Arena Map as the whole opening screen. The brand
   * and the health chip float over the starfield; everything else lives
   * below the fold. The chip is a link into the incidents board, and its
   * label claims only what was checked.
   */
  function arenaHero(mapVM, inc) {
    var parts = [];
    parts.push('<div class="hero">');
    if (mapVM.readable) {
      parts.push(MAP.svg(mapVM));
    } else {
      parts.push(stateBlock(mapVM.state, mapVM.note, ""));
    }
    parts.push('<div class="hero-brand"><span class="hero-title">The Capitol</span>'
      + '<span class="hero-tag">THE TRADING GAMES \u00b7 read-only</span></div>');
    var label = inc.worst === "ok"
      ? "NO OPEN INCIDENTS"
      : (inc.count + (inc.count === 1 ? " OPEN INCIDENT" : " OPEN INCIDENTS"));
    parts.push('<a class="hero-health hero-health--' + esc(inc.worst) + '" href="#incidents" '
      + 'title="Checks: QC verdict on the tape, source readability, snapshot age. '
      + 'Snapshot ' + esc(inc.fresh.age_text) + '.">'
      + '<span class="hero-health-dot"></span>' + esc(label) + "</a>");
    parts.push('<a class="hero-hint" href="#incidents" aria-label="Scroll to the health board">'
      + "\u25be</a>");
    parts.push("</div>");
    return parts.join("");
  }

  /** The map's text twin, below the fold — same facts, keyboard-navigable. */
  function arenaLegendSection(mapVM) {
    var inner = [];
    inner.push(stateBlock(mapVM.state, mapVM.note, ""));
    inner.push('<p class="footnote">The burst at the centre is the recorded tape \u2014 one mote '
      + "per clean recording day-feed. The ring is the platform's organs; each is a door. "
      + "A mostly hollow map is a season about to start, not a broken page.</p>");
    inner.push(MAP.legendHtml(mapVM));
    return section("arena-legend", "The map, in words",
      "Every constellation's facts, readable without the picture.", inner.join(""));
  }

  /**
   * The health board: one row per proven incident, expandable to the fix.
   * details/summary keeps it dependency-free and keyboard-native.
   */
  function incidentRow(r) {
    return '<details class="incident incident--' + esc(r.severity) + '">'
      + '<summary><span class="chip chip--' + esc(r.severity === "bad" ? "bad" : "warn") + '">'
      + esc(r.severity === "bad" ? "OUTAGE" : "WARNING") + "</span>"
      + '<span class="incident-title">' + esc(r.title) + "</span></summary>"
      + '<div class="incident-body"><p>' + esc(r.detail) + "</p>"
      + '<p class="incident-fix"><strong>How to fix:</strong> ' + esc(r.fix) + "</p></div>"
      + "</details>";
  }

  function incidentsSection(inc) {
    var inner = [];
    if (inc.rows.length === 0) {
      inner.push('<div class="allclear"><span class="chip chip--ok">CLEAR</span> '
        + "No open incidents. Checks run: QC verdict on the tape, source readability, "
        + "snapshot age (currently " + esc(inc.fresh.age_text) + "). "
        + "A clear board means these checks passed \u2014 not that nothing can be wrong.</div>");
    } else {
      inner.push('<div class="incident-list">' + inc.rows.map(incidentRow).join("") + "</div>");
    }
    return section("incidents", "Health",
      "Outages and errors the snapshots can prove \u2014 open a row for the fix.",
      inner.join(""));
  }


  // ================================================== the star map (D-140)
  // The seven destinations and the shell they share. Every function below
  // is still a string renderer with no DOM access; boot.js wires the
  // behaviour (needle, filters, tabs, Quantbot) onto the classes used here.

  var GLYPH_UNAVAILABLE = "⊘";   // ⊘ — always beside red, never colour alone

  function stardot(state, size) {
    var s = "faint";
    if (state === "lit" || state === "live") { s = "lit"; }
    else if (state === "ok") { s = "ok"; }
    else if (state === "bad") { s = "bad"; }
    else if (state === "unavailable" || state === "unknown") { s = "unavailable"; }
    return '<span class="stardot stardot--' + s + (size ? " stardot--" + esc(size) : "")
      + '" aria-hidden="true"></span>'
      + (s === "unavailable"
        ? '<span class="glyph-unavailable" title="could not read">' + GLYPH_UNAVAILABLE + "</span>"
        : "");
  }

  function stamp(t, small) {
    return '<span class="stamp' + (small ? " stamp--sm" : "") + '">' + esc(t) + "</span>";
  }

  function unavailableText(t) {
    return '<span class="unavailable-text">' + GLYPH_UNAVAILABLE + " " + esc(t) + "</span>";
  }

  /** Seeded starfield: the same sky every visit. Nothing here moves. */
  function sky(page) {
    var seed = "sky:" + page + ":";
    var stars = [];
    for (var i = 0; i < 150; i++) {
      // the axis goes FIRST in the seed: neighbouring seeds hash to
      // neighbouring values, and "i:x" next to "i:y" drew a diagonal streak
      var x = Math.round(VM.unit("x:" + i + ":" + seed) * 1000) / 10;
      var y = Math.round(VM.unit("y:" + i + ":" + seed) * 1000) / 10;
      var r = (0.35 + VM.unit("r:" + i + ":" + seed) * 1.15).toFixed(2);
      var o = (0.14 + VM.unit("o:" + i + ":" + seed) * 0.5).toFixed(2);
      stars.push('<circle class="sky-star" cx="' + x + '%" cy="' + y + '%" r="' + r
        + '" opacity="' + o + '"/>');
    }
    return '<svg class="sky" aria-hidden="true" focusable="false">' + stars.join("") + "</svg>"
      + '<div class="haze" aria-hidden="true"></div>';
  }

  function topbar(fresh, here) {
    return '<header class="topbar">'
      + '<nav class="crumbs" aria-label="You are here">'
      + '<a href="index.html">ATLAS</a>'
      + '<span class="crumb-sep" aria-hidden="true"></span>'
      + '<span class="crumb-here" aria-current="page">' + esc(here) + "</span>"
      + "</nav>"
      + freshnessBanner(fresh)
      + "</header>";
  }

  function titlebar(t) {
    var chips = (t.chips || []).map(function (c) { return chip(c.tone, c.label); }).join("");
    var right = (t.right || []).map(function (line) { return "<p>" + esc(line) + "</p>"; }).join("");
    return '<div class="titlebar">'
      + '<div class="title-left"><div class="title-row">' + stardot(t.state || "faint")
      + '<h1 class="page-title">' + esc(t.title) + "</h1></div>"
      + (chips ? '<div class="title-chips">' + chips + "</div>" : "")
      + "</div>"
      + '<div class="title-right">' + right + (t.stamp ? stamp(t.stamp) : "") + "</div>"
      + "</div>";
  }

  /**
   * Quantbot, honestly: the pill and the panel exist, and the panel says in
   * its first line that nothing behind it is connected. Track CB is not
   * built; no text typed here reaches a model, and nothing here can ever
   * reach an order (CLAUDE.md: LLM components have zero write access).
   */
  function quantbot() {
    return '<div class="scrim" id="qb-scrim" hidden></div>'
      + '<div class="qb" id="qb">'
      + '<section class="qb-panel" id="qb-panel" role="dialog" aria-label="Quantbot" hidden>'
      + '<header class="qb-head">' + stardot("faint", "sm") + "<b>Quantbot</b>"
      + stamp("not connected", true)
      + '<button class="qb-close" type="button" aria-label="Close Quantbot">close</button>'
      + "</header>"
      + '<div class="qb-log" id="qb-log" aria-live="polite">'
      + "<p>Quantbot is not connected. Track CB (read-only questions over these snapshots) is "
      + "not built yet: nothing typed here reaches a model, and nothing here can move capital.</p>"
      + "</div>"
      + '<form class="qb-in" id="qb-form">'
      + '<label class="sr-only" for="qb-input">Ask Quantbot</label>'
      + '<input id="qb-input" type="text" autocomplete="off" '
      + 'placeholder="Ask about any number on this page…">'
      + '<button type="submit">Send</button></form>'
      + "</section>"
      + '<button class="qb-pill" id="qb-pill" type="button" aria-expanded="false" '
      + 'aria-controls="qb-panel">' + stardot("faint", "sm") + "Quantbot</button>"
      + "</div>";
  }

  /** The in-card absence: dashed for "nothing yet", the loud block for "could not read". */
  function absent(state, note, sentence, stampTxt) {
    if (state === "unavailable" || state === "unknown") { return stateBlock(state, note, ""); }
    return '<div class="empty">' + stardot("faint") + "<p>" + esc(sentence) + "</p>"
      + (stampTxt ? stamp(stampTxt, true) : "") + "</div>";
  }
  function absentRow(state, note, sentence) {
    if (state === "unavailable" || state === "unknown") { return stateBlock(state, note, ""); }
    return '<div class="empty empty--row">' + stardot("faint", "sm") + "<p>" + esc(sentence)
      + "</p></div>";
  }

  function card(o) {
    var mods = (o.glass ? " card--glass" : "") + (o.dashed ? " card--dashed" : "")
      + (o.cls ? " " + o.cls : "");
    var chips = (o.chips || []).map(function (c) { return chip(c.tone, c.label); }).join(" ");
    var head = (o.title === undefined) ? ""
      : '<header class="card-head">' + (o.dot ? stardot(o.dot, "sm") : "")
        + "<h2>" + esc(o.title) + "</h2>" + chips + '<span class="grow"></span>'
        + (o.stamp ? stamp(o.stamp, true) : "") + "</header>";
    return '<section class="card' + mods + '"' + (o.id ? ' id="' + esc(o.id) + '"' : "") + ">"
      + head + (o.body || "")
      + (o.note ? '<p class="card-note">' + esc(o.note) + "</p>" : "")
      + (o.foot ? '<div class="card-foot">' + o.foot + "</div>" : "")
      + "</section>";
  }

  function kvline(k, v, tone) {
    return '<div class="kvline"><span class="k">' + esc(k) + '</span><span class="v'
      + (tone ? " " + esc(tone) : "") + '">' + esc(v) + "</span></div>";
  }

  function trow(cells, cols, extra) {
    return '<div class="trow' + (extra ? " " + extra : "") + '" style="grid-template-columns:'
      + cols + '">' + cells.join("") + "</div>";
  }

  function stateTone(status) {
    if (/live|village/i.test(status)) { return "ok"; }
    if (/paper|bench|arena|test/i.test(status)) { return "ink"; }
    if (/kill|dead/i.test(status)) { return "bad"; }
    if (/cryo|froz/i.test(status)) { return "warn"; }
    return "empty";
  }

  // ------------------------------------------------------------- Atlas

  var ATLAS_DESKTOP = {w: 1200, h: 640, cx: 775, cy: 320, r: 130, rd: 240, side: true,
    money: 36, delta: 14, wrap: 26};
  var ATLAS_PHONE = {w: 390, h: 560, cx: 195, cy: 290, r: 92, rd: 142, side: false,
    money: 24, delta: 10.5, wrap: 0, short: true, lab: 11};

  function destAngle(i, n) { return -90 + (i + 0.5) * 360 / n; }
  function polar(cx, cy, r, deg) {
    var a = deg * Math.PI / 180;
    return {x: cx + r * Math.cos(a), y: cy + r * Math.sin(a)};
  }
  function f1(n) { return String(Math.round(n * 10) / 10); }
  function wrapWords(s, width) {
    var lines = [];
    var cur = "";
    String(s).split(/\s+/).forEach(function (w) {
      if (cur && (cur + " " + w).length > width) { lines.push(cur); cur = w; }
      else { cur = cur ? cur + " " + w : w; }
    });
    if (cur) { lines.push(cur); }
    return lines;
  }
  /** Where the needle rests: on the first lit door, else on the first door. */
  function restAngle(vm) {
    var n = vm.dests.length;
    for (var i = 0; i < n; i++) { if (vm.dests[i].lit) { return destAngle(i, n); } }
    return destAngle(0, n);
  }

  function atlasSvg(vm, G, variant) {
    var n = vm.dests.length;
    var cx = G.cx, cy = G.cy;
    var p = [];
    var i, a, q;
    p.push('<svg class="atlas-svg atlas-svg--' + variant + '" viewBox="0 0 ' + G.w + " " + G.h
      + '" preserveAspectRatio="xMidYMid meet" role="group" aria-labelledby="atlas-title-' + variant
      + '"><title id="atlas-title-' + variant
      + '">The Atlas: seven destinations around the all-time dial</title>');
    for (i = 0; i < n; i++) {
      a = destAngle(i, n);
      var s1 = polar(cx, cy, G.r + 8, a);
      var s2 = polar(cx, cy, G.rd - 12, a);
      p.push('<line class="dest-line" x1="' + f1(s1.x) + '" y1="' + f1(s1.y) + '" x2="' + f1(s2.x)
        + '" y2="' + f1(s2.y) + '"/>');
    }
    p.push('<circle class="ring-glow" cx="' + cx + '" cy="' + cy + '" r="' + G.r + '"/>');
    p.push('<circle class="ring-face" cx="' + cx + '" cy="' + cy + '" r="' + (G.r - 5) + '"/>');
    for (i = 0; i < n; i++) {
      a = destAngle(i, n);
      var t1 = polar(cx, cy, G.r - 6, a);
      var t2 = polar(cx, cy, G.r + 6, a);
      p.push('<line class="ring-tick" x1="' + f1(t1.x) + '" y1="' + f1(t1.y) + '" x2="' + f1(t2.x)
        + '" y2="' + f1(t2.y) + '"/>');
    }
    // needle then hub: the hub takes the needle's colour via the sibling rule
    var rest = restAngle(vm);
    p.push('<g class="needle" data-rest="' + f1(rest) + '" style="transform-box:view-box;'
      + "transform-origin:" + cx + "px " + cy + "px;transform:rotate(" + f1(rest) + 'deg)">'
      + '<path d="M ' + cx + " " + (cy - 5) + " L " + (cx + G.r - 22) + " " + cy + " L " + cx + " "
      + (cy + 5) + ' Z"/></g>');
    p.push('<circle class="hub" cx="' + cx + '" cy="' + cy + '" r="5"/>');
    // the dial
    var d = vm.dial;
    var moneyTone = d.delta_tone;
    var moneyText = d.delta;
    p.push('<text class="ring-title" x="' + cx + '" y="' + f1(cy - G.r * 0.56) + '" text-anchor="middle">'
      + "THE CAPITOL</text>");
    p.push('<text class="ring-eyebrow" x="' + cx + '" y="' + f1(cy - G.r * 0.27) + '" text-anchor="middle">'
      + "ALL-TIME UP / DOWN</text>");
    p.push('<text class="ring-money ' + esc(moneyTone) + '" x="' + cx + '" y="' + f1(cy + G.money * 0.36)
      + '" text-anchor="middle" style="font-size:' + G.money + 'px">'
      + (moneyTone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(moneyText) + "</text>");
    p.push('<text class="ring-delta ' + esc(d.money_tone) + '" x="' + cx + '" y="' + f1(cy + G.r * 0.42)
      + '" text-anchor="middle" style="font-size:' + G.delta + 'px">' + esc(d.money)
      + (G.short ? " deposited" : " deposited · no trades") + "</text>");
    p.push('<text class="ring-stamp" x="' + cx + '" y="' + f1(cy + G.r * 0.62) + '" text-anchor="middle">'
      + esc(G.short ? d.stamp.split(" · as of ")[0] : d.stamp) + "</text>");
    p.push('<g class="ring-open" role="button" tabindex="0" aria-expanded="false" aria-controls="brk">'
      + '<rect x="' + (cx - 46) + '" y="' + f1(cy + G.r * 0.68) + '" width="92" height="20" fill="transparent"/>'
      + '<text class="ring-chev" x="' + cx + '" y="' + f1(cy + G.r * 0.82) + '" text-anchor="middle">'
      + "breakdown ▾</text></g>");
    // the seven doors
    for (i = 0; i < n; i++) {
      var dd = vm.dests[i];
      a = destAngle(i, n);
      q = polar(cx, cy, G.rd, a);
      var cos = Math.cos(a * Math.PI / 180);
      var sin = Math.sin(a * Math.PI / 180);
      var bits = dd.sub.split(" · lights ");
      var lines = G.side
        ? wrapWords(bits[0], G.wrap).concat(bits[1] ? wrapWords("lights " + bits[1], G.wrap) : [])
        : [];
      var anchor, tx, ty, above = false;
      if (G.side && cos > 0.35) { anchor = "start"; tx = q.x + 18; ty = q.y + 5; }
      else if (G.side && cos < -0.35) { anchor = "end"; tx = q.x - 18; ty = q.y + 5; }
      else {
        anchor = "middle"; tx = q.x;
        above = sin < 0;
        ty = above ? q.y - 16 - lines.length * 14 : q.y + (G.side ? 28 : 22);
      }
      var text = '<text class="lab" x="' + f1(tx) + '" y="' + f1(ty) + '" text-anchor="' + anchor + '"'
        + (G.lab ? ' style="font-size:' + G.lab + 'px"' : "") + ">" + esc(dd.label) + "</text>";
      lines.forEach(function (ln, j) {
        text += '<text class="sub" x="' + f1(tx) + '" y="' + f1(ty + 15 + j * 14) + '" text-anchor="'
          + anchor + '">' + esc(ln) + "</text>";
      });
      p.push('<a class="dest dest--' + esc(dd.state) + '" href="' + esc(dd.href) + '" data-dest="'
        + esc(dd.id) + '" data-angle="' + f1(a) + '" data-label="' + esc(dd.label)
        + '" aria-label="' + esc(dd.label + " — " + dd.sub) + '">'
        + '<circle class="dot-halo" cx="' + f1(q.x) + '" cy="' + f1(q.y) + '" r="11"/>'
        + '<circle class="dot" cx="' + f1(q.x) + '" cy="' + f1(q.y) + '" r="5"/>'
        + (dd.state === "unavailable"
          ? '<text class="glyph" x="' + f1(q.x + 8) + '" y="' + f1(q.y - 8) + '">' + GLYPH_UNAVAILABLE + "</text>"
          : "")
        + text + "</a>");
    }
    p.push("</svg>");
    return p.join("");
  }

  function scoreboardHtml(b) {
    var filters = b.filters.map(function (f, i) {
      var key = f === "All" ? "all" : (/^D\d$/.test(f) ? "district" : "book");
      var val = f === "All" ? "" : (key === "book" ? f.toLowerCase() : f);
      return '<button class="filter" type="button" aria-pressed="' + (i === 0 ? "true" : "false")
        + '" data-key="' + key + '" data-val="' + esc(val) + '">' + esc(f)
        + ' <span class="count">' + esc(VM.count(b.counts[f] || 0)) + "</span></button>";
    }).join("");
    var rows = b.rows.map(function (r, i) {
      return '<div class="sb-row" data-book="' + esc(r.book) + '" data-district="' + esc(r.district) + '">'
        + '<button class="row-expand" type="button" aria-expanded="false" aria-controls="sb-body-' + i + '">'
        + '<div class="sb-head"><div class="left"><span class="name">' + esc(r.name) + "</span>"
        + '<div class="chips">' + r.chips.map(function (c) { return chip("ink", c); }).join("") + "</div></div>"
        + '<div class="right"><span class="rec">' + esc(r.record) + "</span>"
        + stamp(r.book === "draft" ? "draft · no book" : r.book + " book", true) + "</div></div></button>"
        + '<div class="row-body" id="sb-body-' + i + '" hidden>'
        + kvline("positions", r.positions) + kvline("shadow book", r.shadow)
        + kvline("transactions", VM.count(r.tx))
        + '<a class="btn-dashed" href="research.html#' + esc(r.id) + '">dossier →</a>'
        + "</div></div>";
    }).join("");
    var empty = b.rows.length ? ""
      : (b.state === "unavailable" || b.state === "unknown"
        ? stateBlock(b.state, b.note, "")
        : '<p class="sb-empty">No tribute is registered yet — the board fills at the first '
          + "registered tribute.</p>");
    return '<aside class="card card--glass score" id="scoreboard" aria-label="Scoreboard">'
      + '<button class="sb-toggle" type="button" aria-expanded="false" aria-controls="sb-body">'
      + '<span><span class="t">Scoreboard</span><span class="s">' + esc(VM.count(b.rows.length))
      + " strategies · " + esc(VM.count(b.active)) + ' active</span></span><span class="chev">▾</span></button>'
      + '<header class="card-head"><h2>Scoreboard</h2><span class="grow"></span>' + stamp(b.stamp, true) + "</header>"
      + '<div class="sb-body" id="sb-body">'
      + '<div class="filters" data-list="sb-list" aria-label="Filter strategies">' + filters + "</div>"
      + '<div class="sb-list" id="sb-list">' + rows + empty + liveButEmpty(b.state, b.rows.length, "tributes") + "</div>"
      + '<p class="sb-foot">' + esc(b.foot) + "</p>"
      + "</div></aside>";
  }

  function breakdownHtml(d) {
    var rows = d.rows.map(function (r) {
      return '<div class="brk-row"><div><div class="l">' + esc(r.label) + '</div><div class="n">'
        + esc(r.note) + '</div></div><span class="v ' + esc(r.tone) + '">'
        + (r.tone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(r.value) + "</span></div>";
    }).join("");
    return '<div class="card card--glass brk" id="brk" hidden>'
      + '<div class="brk-head"><span class="eyebrow">All-time, in pieces</span>' + stamp(d.stamp, true) + "</div>"
      + rows
      + (d.spend_state === "unavailable" || d.spend_state === "unknown"
        ? stateBlock(d.spend_state, d.spend_note, "") : "")
      + "</div>";
  }

  function atlasLegend(vm) {
    var items = vm.dests.map(function (d) {
      var bits = d.sub.split(" · lights ");
      var word = d.state === "lit" ? "lit — a real record is behind this door"
        : (d.state === "unavailable" ? GLYPH_UNAVAILABLE + " could not read its source"
          : "not yet — lights " + (bits[1] || d.lights));
      return '<li class="atlas-legend-row atlas-legend-row--' + esc(d.state) + '"><a href="' + esc(d.href) + '">'
        + stardot(d.state, "sm") + '<span class="lab">' + esc(d.label) + '</span><span class="sub">' + esc(bits[0])
        + '</span></a><span class="word">' + esc(word) + "</span></li>";
    }).join("");
    return '<nav class="atlas-legend" aria-label="The map, in words">'
      + '<h2 class="eyebrow">The map, in words</h2><ul>' + items + "</ul>"
      + '<p class="footnote">The dial reads ' + esc(vm.dial.delta) + " all-time: " + esc(vm.dial.money)
      + " deposited (RULES §6: nothing is funded before Phase 4 acceptance), no trades, and the running "
      + "costs the ledger records. A faint door is a season about to start, not a broken page.</p>"
      + "</nav>";
  }

  function atlasPage(vm) {
    return '<div class="atlas" id="atlas">'
      + atlasSvg(vm, ATLAS_DESKTOP, "desktop")
      + atlasSvg(vm, ATLAS_PHONE, "phone")
      + '<div class="atlas-brand"><span class="name">THE CAPITOL · THE TRADING GAMES · read-only</span>'
      + freshnessBanner(vm.fresh) + "</div>"
      + scoreboardHtml(vm.board)
      + breakdownHtml(vm.dial)
      + '<div class="toast" id="toast" role="status" aria-live="polite"></div>'
      + "</div>"
      + atlasLegend(vm);
  }

  // ------------------------------------------------------------ Ledger

  function gaugeSvg(pct) {
    var r = 86, c = 2 * Math.PI * r;
    var ticks = "";
    for (var i = 0; i < 12; i++) {
      var q1 = polar(100, 100, r - 14, i * 30), q2 = polar(100, 100, r - 9, i * 30);
      ticks += '<line class="ticks" x1="' + f1(q1.x) + '" y1="' + f1(q1.y) + '" x2="' + f1(q2.x) + '" y2="' + f1(q2.y) + '"/>';
    }
    return '<svg viewBox="0 0 200 200" aria-hidden="true">' + ticks
      + '<circle class="track" cx="100" cy="100" r="' + r + '"/>'
      + (pct === null
        ? '<circle class="unknown" cx="100" cy="100" r="' + r + '"/>'
        : '<circle class="fill" cx="100" cy="100" r="' + r + '" stroke-dasharray="' + f1(c * pct) + " " + f1(c)
          + '" transform="rotate(-90 100 100)"/>')
      + "</svg>";
  }

  function ledgerPage(vm) {
    var sp = vm.spend;
    var unav = (sp.state === "unavailable" || sp.state === "unknown");
    var parts = [];
    parts.push(titlebar({
      title: "Ledger", state: unav ? "unavailable" : (sp.months.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(sp.months.length) + " months on record"},
        {tone: vm.gate.tripped ? "ok" : "empty", label: vm.gate.tripped ? "hardware gate open" : "hardware gate closed"}],
      right: ["Every dollar the platform costs, by month — and the gate that decides whether a machine is bought."],
      stamp: vm.stamp
    }));
    // by month
    var legend = sp.cats.map(function (c) {
      return '<span><i class="swatch" style="opacity:' + c.op + '"></i>' + esc(c.label)
        + (c.running ? "" : " <small>(build)</small>") + "</span>";
    }).join("");
    var bars = vm.bars.map(function (b) {
      var segs = b.segs.map(function (s) {
        return '<i class="seg" style="height:' + s.h + "px;opacity:" + s.op + '" title="' + esc(s.label) + '"></i>';
      }).join("");
      return '<div class="bar-col"><span class="amt' + (b.zero ? " zero" : "") + '">' + esc(b.text) + "</span>"
        + '<div class="stack' + (b.zero ? " zero" : "") + '">' + segs + "</div>"
        + '<span class="mon' + (b.zero ? " zero" : "") + '">' + esc(b.label) + "</span></div>";
    }).join("");
    var catrows = sp.cats.map(function (c) {
      return '<span class="c"><i class="swatch" style="opacity:' + c.op + '"></i>' + esc(c.label)
        + (c.running ? "" : " <small>build · excluded from running costs (D-136)</small>") + "</span>"
        + '<span class="a">' + esc(c.text) + "</span>";
    }).join("");
    var monthBody = sp.months.length
      ? '<div class="legend-cats">' + legend + "</div>" + '<div class="bars">' + bars + "</div>"
        + '<div class="catrows">' + catrows + '<span class="c">All-time</span><span class="a">' + esc(vm.all_time_text) + "</span></div>"
      : absent(sp.state, sp.note, "No ledger line yet. The first row in a ledger/<month>.md table lights this chart.", sp.stamp);
    parts.push('<div class="ledger-grid">');
    parts.push(card({title: "Spend by month", chips: [{tone: "ink", label: vm.window_label}], stamp: sp.stamp,
      cls: "ledger-months", body: monthBody,
      foot: "<span>stacked by category · six-month window</span><span>all-time " + esc(vm.all_time_text) + "</span>"}));
    // gauge
    var g = vm.gate;
    var slots = g.slots.map(function (s) {
      return '<div class="gate-month' + (s.await ? " await" : "") + '"><div class="top"><span>' + esc(s.label)
        + "</span><span>" + esc(s.amount) + '</span></div><div class="track"><i style="width:' + s.pct + '%"></i></div>'
        + '<span class="n">' + esc(s.note) + "</span></div>";
    }).join("");
    var gaugeBody = unav
      ? stateBlock(sp.state, sp.note, "")
      : '<div class="gauge-wrap"><div class="gauge">' + gaugeSvg(g.pct)
        + '<div class="centre"><span class="big">' + (g.pct === null ? unavailableText(g.value_text) : esc(g.value_text))
        + "<small>of " + esc(g.threshold_text) + '</small></span><span class="label">LLM spend · ' + esc(g.latest_label) + "</span></div></div>"
        + '<p class="footnote">' + esc(g.pct_text) + "</p></div>"
        + (slots ? '<div class="gate-months">' + slots + "</div>"
          : '<p class="card-note">No month on record yet — the three slots appear with the first ledger line.</p>')
        + '<div class="gate-foot"><span>streak ' + esc(g.streak === null ? MISSING : VM.count(g.streak)) + " of "
        + esc(VM.count(g.months_required)) + " months</span>"
        + chip(g.tripped ? "ok" : "empty", g.tripped ? "GATE OPEN" : "GATE CLOSED") + "</div>";
    parts.push(card({title: "Hardware gate", cls: "ledger-gauge", stamp: "D-012", body: gaugeBody, note: g.plain}));
    // running costs + subscriptions
    var subs = vm.subscriptions;
    var subBody;
    if (unav) {
      subBody = stateBlock(sp.state, sp.note, "");
    } else if (subs && subs.length) {
      subBody = trow(['<span class="label">service</span>', '<span class="label r">per month</span>',
        '<span class="label">since</span>', '<span class="label">note</span>'], "1.2fr auto 1fr 2fr", "trow--head")
        + subs.map(function (s) {
          var ss = s && typeof s === "object" ? s : {};
          return trow(['<span class="name">' + esc(VM.text(ss.name)) + "</span>",
            '<span class="v r">' + esc(VM.usd(ss.amount_usd)) + "</span>",
            '<span class="v v--dim">' + esc(VM.text(ss.since)) + "</span>",
            '<span class="note">' + esc(VM.text(ss.note)) + "</span>"], "1.2fr auto 1fr 2fr", "trow--hover");
        }).join("");
    } else {
      subBody = absent(sp.state, sp.note,
        subs === null ? "No standing subscription is exported yet — the ledger README table feeds this list."
          : "No standing subscription. The first recurring line in the ledger lights this list.", sp.stamp);
    }
    parts.push('<div class="card ledger-run"><div class="left"><span class="eyebrow">Running costs</span>'
      + '<span class="bignum ' + esc(vm.running_tone) + '">' + (vm.running_tone === "unavailable" ? unavailableText(vm.running_text) : esc(vm.running_text)) + "</span>"
      + "<p>VPS, data, fees and the operations LLM. Building costs are not running costs (D-136) and stay out of this figure.</p>"
      + stamp(sp.stamp, true) + "</div><div>"
      + '<header class="card-head"><h2>Standing subscriptions</h2><span class="grow"></span>' + stamp("ledger/README.md", true) + "</header>"
      + subBody + "</div></div>");
    parts.push("</div>");
    // line items
    var lines = vm.lines;
    var lineBody;
    if (unav) {
      lineBody = stateBlock(sp.state, sp.note, "");
    } else if (lines && lines.length) {
      lineBody = trow(['<span class="label">date</span>', '<span class="label">category</span>',
        '<span class="label r">amount</span>', '<span class="label">note</span>'], "110px 130px 100px 1fr", "trow--head")
        + lines.map(function (l) {
          var ll = l && typeof l === "object" ? l : {};
          var cat = VM.text(ll.category);
          return trow(['<span class="v v--dim">' + esc(VM.text(ll.date)) + "</span>",
            chip("ink", RULES.spend_category_labels[cat] || cat),
            '<span class="v r">' + esc(VM.usd(ll.amount_usd)) + "</span>",
            '<span class="note">' + esc(VM.text(ll.note)) + "</span>"], "110px 130px 100px 1fr", "trow--hover");
        }).join("");
    } else {
      lineBody = absent(sp.state, sp.note,
        lines === null ? "Line items are not exported yet — the ledger tables feed this list."
          : "No line yet. The first row in a ledger month table lands here.", sp.stamp);
    }
    parts.push(card({title: "Line items", chips: [{tone: "ink", label: (lines ? VM.count(lines.length) : MISSING) + " most recent"}],
      stamp: sp.stamp, body: lineBody,
      foot: "<span>newest first · building and running lines both shown</span><span>sum " + esc(vm.lines_total_text) + "</span>"}));
    if (sp.malformed.length) {
      parts.push(card({title: "Lines the exporter could not parse", chips: [{tone: "warn", label: VM.count(sp.malformed.length) + " malformed"}],
        body: '<div class="card-body"><ul class="plainlist">' + sp.malformed.map(function (m) { return "<li>" + esc(m) + "</li>"; }).join("") + "</ul></div>",
        note: "These rows exist in the ledger and are NOT in any figure above. Fix the row; the totals here are lower bounds until then."}));
    }
    return parts.join("");
  }

  // ---------------------------------------------------------- Research

  function tcardHtml(c) {
    var kills = c.kill_criteria.length
      ? c.kill_criteria.map(function (k) {
        return '<div class="kv"><span class="k">' + esc(k.k) + '</span><span class="v">' + esc(k.v) + "</span></div>";
      }).join("")
      : '<p class="none">' + esc(MISSING) + " no kill criteria present in the snapshot</p>";
    var mech = c.mechanism_present
      ? '<p class="mechanism">' + esc(c.mechanism) + "</p>"
      : '<p class="mechanism mechanism--absent">' + GLYPH_UNAVAILABLE
        + " no mechanism paragraph in the snapshot — a tribute cannot be admitted without one.</p>";
    return '<article class="card tcard" id="' + esc(c.id) + '" data-tribute="' + esc(c.id) + '">'
      + '<div class="tc-head"><div><span class="tc-id">' + esc(c.id) + "</span><h3>" + esc(VM.humanName(c.name)) + "</h3></div>"
      + '<div class="chips">' + chip("ink", c.family) + " " + chip("ink", c.district) + " " + chip(stateTone(c.status), c.status) + "</div></div>"
      + '<div class="tc-body"><span class="label">Mechanism — the reason the edge should exist, written before any backtest, verbatim</span>'
      + mech
      + '<span class="label">Kill criteria — ' + esc(RULES.glossary["kill criteria"]) + "</span>"
      + '<div class="kvs">' + kills + "</div>"
      + '<div class="kvs"><div class="kv"><span class="k">horizon</span><span class="v">' + esc(c.horizon) + "</span></div>"
      + '<div class="kv"><span class="k">predicted sign</span><span class="v">' + esc(c.predicted_sign) + "</span></div></div>"
      + "</div>"
      + '<div class="tc-foot"><span>holdout ' + esc(c.holdout_period) + "</span><span>trials at entry "
      + esc(c.trials_at_entry) + "</span><span>" + esc(c.manifest_path) + "</span></div>"
      + "</article>";
  }

  function researchPage(vm) {
    var tr = vm.tributes;
    var reg = vm.registry;
    var regUnav = (reg.state === "unavailable" || reg.state === "unknown");
    var parts = [];
    parts.push(titlebar({
      title: "Research", state: tr.state === "unavailable" ? "unavailable" : (tr.cards.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(tr.cards.length) + " tributes"},
        {tone: "ink", label: VM.count(vm.hypotheses.length) + " hypotheses"},
        {tone: "ink", label: VM.count(vm.amendments.length) + " amendments"}],
      right: ["What we intend to test, written before any backtest — and the rules that bind the test."],
      stamp: vm.tstamp
    }));
    var path = vm.path.map(function (s, i) {
      return (i ? '<span class="link" aria-hidden="true"></span>' : "")
        + '<span class="pstep">' + stardot(s.lit ? "lit" : "faint", "sm") + esc(s.label)
        + ' <span class="count">' + esc(VM.count(s.count)) + "</span></span>";
    }).join("");
    parts.push(card({title: "Where every idea stands", stamp: vm.tstamp,
      body: '<div class="status-path">' + path + '<span class="grow"></span><p>registered → in arena → judged → cryo / graveyard</p></div>'}));
    var cards = tr.cards.length
      ? '<div class="grid grid--2">' + tr.cards.map(tcardHtml).join("") + "</div>"
      : card({title: "Tribute dossiers", stamp: vm.tstamp,
        body: absent(tr.state, tr.note, "No tribute is registered. The first manifest under tributes/ lights this shelf.", vm.tstamp)});
    parts.push('<div class="section"><div class="sectionhead"><span class="eyebrow">Tribute dossiers</span>'
      + stamp(vm.tstamp, true) + "</div>" + cards + liveButEmpty(tr.state, tr.cards.length, "tributes") + "</div>");
    // hypotheses
    var hypBody;
    if (regUnav) { hypBody = stateBlock(reg.state, reg.note, ""); }
    else if (vm.hypotheses.length) {
      hypBody = '<div class="table-scroll"><table><thead><tr><th>id</th><th>hypothesis</th><th>district</th><th>sign</th><th>mechanism</th><th>registered</th></tr></thead><tbody>'
        + vm.hypotheses.map(function (h) {
          return '<tr><th scope="row">' + esc(h.id) + "</th><td>" + esc(h.title) + "</td><td>" + esc(h.district) + "</td><td>"
            + esc(h.sign) + '</td><td class="reason">' + esc(h.mechanism) + "</td><td>" + esc(h.registered)
            + (h.added_by !== MISSING ? " · " + esc(h.added_by) : "") + "</td></tr>";
        }).join("") + "</tbody></table></div>";
    } else {
      hypBody = absent(reg.state, reg.note, "No hypothesis is on the slate. RULES §4 fills this table.", vm.stamp);
    }
    parts.push(card({title: "Pre-registered hypotheses", chips: [{tone: "ink", label: "RULES §4"}], stamp: vm.stamp, body: hypBody,
      note: "Registered before any test. A hypothesis not on this slate cannot be judged; adding one needs a dated amendment."}));
    // amendments + holdout
    var amBody;
    if (regUnav) { amBody = stateBlock(reg.state, reg.note, ""); }
    else if (vm.amendments.length) {
      amBody = vm.amendments.map(function (a) {
        return trow(['<span class="v v--dim">' + esc(a.n) + "</span>", '<span class="v v--dim">' + esc(a.date) + "</span>",
          '<span><span class="name">' + esc(a.title) + '</span><span class="sub">' + esc(a.body) + "</span></span>"], "44px 100px 1fr", "trow--hover");
      }).join("");
    } else {
      amBody = absent(reg.state, reg.note, "No amendment. The original text stands unchanged.", vm.stamp);
    }
    var hoBody;
    if (regUnav) { hoBody = stateBlock(reg.state, reg.note, ""); }
    else if (vm.holdout.length) {
      hoBody = vm.holdout.map(function (h) {
        return trow(['<span class="name">' + esc(h.district) + "</span>", '<span class="v">' + esc(h.period) + "</span>",
          chip("empty", "LOCKED")], "60px 1fr auto", "trow--hover");
      }).join("");
    } else {
      hoBody = absent(reg.state, reg.note, "No holdout period is declared in the rulebook snapshot.", vm.stamp);
    }
    parts.push('<div class="grid grid--2">'
      + card({title: "Amendments", stamp: vm.stamp, body: amBody, note: "RULES.md is append-only: every change is a dated amendment; the original text is never edited."})
      + card({title: "Locked holdout", stamp: vm.stamp, body: hoBody, note: RULES.glossary.holdout})
      + "</div>");
    return parts.join("");
  }

  // -------------------------------------------------------------- Data

  function dataPageHtml(vm) {
    var corn = vm.corn;
    var cUnav = (corn.state === "unavailable" || corn.state === "unknown");
    var parts = [];
    var verdictChip = vm.latest.verdict === "pass" ? {tone: "ok", label: "QC PASS"}
      : (vm.latest.verdict === "fail" ? {tone: "bad", label: "QC FAIL"} : {tone: "empty", label: "no QC report"});
    parts.push(titlebar({
      title: "Data", state: cUnav ? "unavailable" : (vm.feeds.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(vm.feeds.length) + " feeds"}, verdictChip],
      right: ["The recorder, its nightly QC verdict, the 72-hour clock — then the costs, the fill simulator and the guards."],
      stamp: vm.stamp
    }));
    // recorder
    var feedRows = vm.feeds.map(function (f) {
      var tone = f.state === "live" ? "ok" : (f.state === "stale" ? "warn" : (f.state === "off" ? "empty" : "unavailable"));
      return trow([stardot(f.state === "live" ? "lit" : (f.state === "unknown" ? "unavailable" : "faint"), "sm"),
        '<span><span class="name">' + esc(f.venue) + " " + esc(f.symbol) + '</span><span class="sub">' + esc(f.channel) + "</span></span>",
        '<span class="v v--dim r">' + esc(f.age_text) + "</span>", chip(tone, f.state)], "18px 1fr auto auto", "trow--hover");
    }).join("");
    var recBody = vm.feeds.length ? feedRows
      : absent(corn.state, corn.note, "No feed is configured. The recorder's first subscription lights this list.", vm.stamp);
    // qc
    var beats = vm.beats.map(function (b) {
      return '<i class="' + (b.ok ? "" : "miss") + '" style="height:' + (b.ok ? 100 : 45) + '%" title="'
        + esc(b.date) + (b.ok ? " · pass" : " · fail · gaps " + b.gaps) + '"></i>';
    }).join("");
    var v = vm.latest;
    var qcBody = cUnav ? stateBlock(corn.state, corn.note, "")
      : (v.verdict === "unknown"
        ? absent(corn.state, corn.note, "No QC report yet. The first nightly report on the tape lights this card.", vm.stamp)
        : '<div class="card-body"><span class="' + esc(v.verdict) + '">' + (v.verdict === "pass" ? "PASS" : "FAIL") + "</span>"
          + '<div class="kvs"><div class="kv"><span class="k">report date</span><span class="v">' + esc(v.date) + "</span></div>"
          + '<div class="kv"><span class="k">gaps</span><span class="v">' + esc(v.gaps) + "</span></div>"
          + '<div class="kv"><span class="k">missing feeds</span><span class="v">' + esc(v.missing.length ? v.missing.join(", ") : "none") + "</span></div></div>"
          + (v.notes.length ? '<p class="footnote">' + esc(v.notes.join(" · ")) + "</p>" : "")
          + (vm.beats.length ? '<div class="heartbeat" aria-label="last ' + vm.beats.length + ' QC reports">' + beats + "</div>"
            + '<p class="footnote">last ' + esc(VM.count(vm.beats.length)) + " reports · " + esc(VM.count(vm.missed)) + " failed</p>" : "")
          + "</div>");
    // clock
    var ck = vm.clock;
    var frac = ck.elapsed === null ? null : Math.min(1, ck.elapsed / ck.target);
    var clockBody = '<div class="card-body">'
      + '<div class="n-row"><span class="bignum ' + (ck.elapsed === null ? "empty" : "") + '">' + esc(ck.elapsed_text) + '</span><span class="stat"><span class="k">of</span><span class="v live">72h</span></span></div>'
      + '<div class="meter' + (frac === null ? " meter--empty" : "") + '">' + (frac === null ? "" : '<i style="width:' + (Math.round(frac * 1000) / 10) + '%"></i>') + "</div>"
      + '<div class="kvs"><div class="kv"><span class="k">started</span><span class="v">' + esc(ck.started) + "</span></div>"
      + '<div class="kv"><span class="k">completes</span><span class="v">' + esc(ck.completes) + "</span></div>"
      + '<div class="kv"><span class="k">accepted</span><span class="v">' + (ck.accepted ? chip("ok", "ACCEPTED") : chip("empty", "not yet")) + "</span></div></div>"
      + '<p class="footnote">' + esc(RULES.glossary["72h clock"]) + "</p></div>";
    parts.push('<div class="grid grid--3">'
      + card({title: "Recorder", dot: cUnav ? "unavailable" : (vm.feeds.length ? "lit" : "faint"), stamp: vm.stamp, body: recBody})
      + card({title: "Nightly QC", dot: v.verdict === "pass" ? "ok" : (v.verdict === "fail" ? "bad" : (cUnav ? "unavailable" : "faint")), stamp: vm.stamp, body: qcBody})
      + card({title: "72-hour clock", dot: ck.accepted ? "ok" : (ck.elapsed === null ? "faint" : "lit"), stamp: "meta", body: clockBody})
      + "</div>");
    parts.push(incidentsSection(vm.incidents));
    parts.push(calibrationSection(vm.calibration));
    parts.push(fillsimSection(vm.fillsim));
    parts.push(safeguardsSection(vm.safeguards));
    return parts.join("");
  }

  // ----------------------------------------------------------- Testing

  function gateChips(gates) {
    return '<div class="gatechips">' + gates.map(function (g) {
      return '<div class="gatechip"><span class="nm" title="' + esc(g.plain) + '">' + esc(g.n) + " " + esc(g.name) + "</span>"
        + chip(g.tone, g.label) + "</div>";
    }).join("") + "</div>";
  }

  function benchRow(r, i, prefix) {
    var live = r.judged;
    var statOf = function (k, v) {
      return '<div class="stat"><span class="k">' + esc(k) + '</span><span class="v' + (v !== MISSING && live ? " live" : "") + '">' + esc(v) + "</span></div>";
    };
    return '<div class="sb-row" data-district="' + esc(r.district) + '">'
      + '<button class="row-expand" type="button" aria-expanded="false" aria-controls="' + prefix + i + '">'
      + '<div class="sb-head"><div class="left"><span class="name">' + esc(r.name) + " " + stamp(r.id, true) + "</span>"
      + '<div class="chips">' + chip("ink", r.family) + " " + chip("ink", r.district) + " " + chip(stateTone(r.status), r.status) + "</div></div>"
      + '<div class="right"><span class="rec">' + esc(live ? r.outcome : "awaits trial #1") + "</span>" + stamp(live ? "judged" : "not yet judged", true) + "</div></div></button>"
      + '<div class="row-body" id="' + prefix + i + '" hidden>'
      + '<div class="stats">' + statOf("raw Sharpe", r.raw_sharpe) + statOf("deflated Sharpe", r.dsr) + statOf("N at judgment", r.n_at_judgment)
      + statOf("holdout", r.holdout) + statOf("outcome", r.outcome) + "</div>"
      + gateChips(r.gates)
      + '<div class="barline"><span>N at judgment ' + esc(r.n_at_judgment) + '</span><span class="dotsep">·</span><span>bar then ' + esc(MISSING)
      + '</span><span class="dotsep">·</span><span>bar today ' + esc(MISSING) + '</span><span class="dotsep">·</span><span>still clears '
      + esc(live ? MISSING : "not judged") + '</span><span class="grow"></span><span>' + "DSR bar re-checked at every standing N (D-137)" + "</span></div>"
      + (r.blockers.length ? '<p class="footnote">graduation blockers: ' + esc(r.blockers.join("; ")) + "</p>" : "")
      + "</div></div>";
  }

  function testingPage(vm) {
    var tr = vm.tributes, vd = vm.verdicts, trl = vm.trials;
    var nUnav = !(trl.state === "live" || trl.state === "empty");
    var parts = [];
    parts.push(titlebar({
      title: "Testing", state: nUnav ? "unavailable" : (vd.list.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: "N = " + vm.n_text}, {tone: "ink", label: VM.count(vm.pending.length) + " on the bench"},
        {tone: "ink", label: VM.count(vm.judged.length) + " judged"}],
      right: ["The Arena and the Gauntlet: every trial counted, eight gates in order, one verdict."],
      stamp: vm.stamp
    }));
    var tallies = vm.tallies.map(function (t) {
      return '<div class="tally"><span class="label">' + esc(t.label) + '</span><span class="v' + (t.live ? " live" : "") + '">' + esc(t.value) + "</span></div>";
    }).join("");
    parts.push(card({cls: "n-card", body: '<div class="n-hero"><div class="n-row"><span class="n-eq">N =</span>'
      + '<span class="n-big' + (nUnav ? " unavailable" : (vm.n > 0 ? " live" : "")) + '">' + (nUnav ? GLYPH_UNAVAILABLE + " " : "") + esc(vm.n_text) + "</span>"
      + '<div><span class="label">the sacred N</span><p class="footnote">' + esc(RULES.glossary["N (the sacred N)"]) + "</p>"
      + stamp(vm.n_stamp + " · counter of record " + vm.counter_of_record, true) + "</div></div>"
      + (nUnav ? stateBlock(trl.state, trl.note, "") : "")
      + '<div class="tallies">' + tallies + "</div></div>"}));
    var gates = vm.gates.map(function (g) {
      return '<div class="gate">' + stardot("faint", "sm") + '<span class="num">' + esc(g.n) + '</span><span class="nm">' + esc(g.name)
        + '</span><span class="what">' + esc(g.what) + "</span></div>";
    }).join("");
    parts.push(card({title: "The Gauntlet", chips: [{tone: "ink", label: "eight gates, in order"}], stamp: "RULES §5",
      body: '<div class="card-body"><div class="gates">' + gates + "</div></div>",
      note: "A gate lights when a tribute passes it. The holdout runs once, at graduation, and is never read before."}));
    // bench
    var benchBody = vm.pending.length
      ? vm.pending.map(function (r, i) { return benchRow(r, i, "bench-"); }).join("")
      : absent(tr.state, tr.note, "No tribute is on the bench. The first registered tribute enters the Arena as trial #1.", vm.stamp);
    parts.push(card({title: "On the bench", chips: [{tone: "ink", label: VM.count(vm.pending.length)}], stamp: vm.stamp, body: benchBody,
      note: "Open a row for its gate chips. Every value is an em dash until the Arena has run it — nothing here is a placeholder number."}));
    var judgedBody = vm.judged.length
      ? vm.judged.map(function (r, i) { return benchRow(r, i, "judged-"); }).join("")
      : absent(vd.state, vd.note, "No verdict yet — the first lands with trial #1.", vm.stamp);
    parts.push(card({title: "Judged", chips: [{tone: "ink", label: VM.count(vm.judged.length)}], stamp: vm.stamp, body: judgedBody
      + liveButEmpty(vd.state, vd.list.length, "verdicts")}));
    return parts.join("");
  }

  // --------------------------------------------------------- Graveyard

  function graveyardPage(vm) {
    var vd = vm.verdicts;
    var unav = (vd.state === "unavailable" || vd.state === "unknown");
    var parts = [];
    parts.push(titlebar({
      title: "Graveyard", state: unav ? "unavailable" : (vm.stones.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(vm.counts.grave) + " plaques"}, {tone: "ink", label: VM.count(vm.counts.cryo) + " frozen"}],
      right: ["Every dead strategy with its cause of death — and the cryochamber, where a strategy is frozen, not dead."],
      stamp: vm.stamp
    }));
    parts.push('<div class="tabs" role="tablist" aria-label="Graveyard or Cryochamber">'
      + '<button class="tab" role="tab" type="button" aria-selected="true" aria-controls="graveyard-panel" data-tab="graveyard">Graveyard <span class="count">' + esc(VM.count(vm.counts.grave)) + "</span></button>"
      + '<button class="tab" role="tab" type="button" aria-selected="false" aria-controls="cryochamber" data-tab="cryochamber">Cryochamber <span class="count">' + esc(VM.count(vm.counts.cryo)) + "</span></button>"
      + "</div>");
    // graveyard panel
    var filters = vm.causes.map(function (c, i) {
      return '<button class="filter" type="button" aria-pressed="' + (i === 0 ? "true" : "false") + '" data-key="' + (i === 0 ? "all" : "cause")
        + '" data-val="' + esc(i === 0 ? "" : c.label) + '">' + esc(c.label) + ' <span class="count">' + esc(c.count) + "</span></button>";
    }).join("");
    var slots = "";
    for (var i = 0; i < 10; i++) { slots += "<i></i>"; }
    var wall;
    if (unav) {
      wall = stateBlock(vd.state, vd.note, "");
    } else if (vm.stones.length) {
      wall = '<div class="stones" id="stones">' + vm.stones.map(function (s) {
        return '<article class="stone real" data-cause="' + esc(s.cause) + '"><div class="top"><span class="name">' + esc(s.name) + "</span>" + stamp(s.id, true) + "</div>"
          + '<div class="chips">' + chip("ink", s.family) + " " + chip("ink", s.district) + " " + chip("bad", s.cause) + "</div>"
          + '<p class="footnote">' + esc(s.memo) + '</p><div class="foot"><span>N at death ' + esc(s.n) + "</span></div></article>";
      }).join("") + "</div>";
    } else {
      wall = '<div class="wall"><div class="wall-slots" aria-hidden="true">' + slots + "</div>"
        + '<div class="empty">' + stardot("faint") + "<p>" + esc("No deaths yet — " + RULES.empty_frames.graveyard.milestone) + "</p>" + stamp(vm.stamp, true) + "</div>"
        + '<aside class="specimen" aria-label="What a plaque carries"><span class="eyebrow">What a plaque carries</span>'
        + '<div class="stone"><div class="top"><span>strategy name</span>' + stamp("T-id", true) + '</div><div class="chips">' + chip("empty", "family") + " " + chip("empty", "district") + " " + chip("empty", "cause of death") + "</div>"
        + '<div class="foot"><span>N at death</span><span>memo</span></div></div>'
        + '<p class="footnote">Causes are drawn from the pre-registered kill criteria: ' + esc(RULES.death_causes.join(", ")) + ".</p></aside></div>";
    }
    parts.push('<section class="tabpanel" id="graveyard-panel" role="tabpanel" data-tab="graveyard">'
      + card({title: "The kill wall", stamp: vm.stamp,
        body: '<div class="filters" data-list="stones" style="padding:12px 18px 0">' + filters + "</div>" + wall + liveButEmpty(vd.state, vd.list.length, "verdicts")})
      + "</section>");
    // cryochamber panel
    var cryo;
    if (unav) {
      cryo = stateBlock(vd.state, vd.note, "");
    } else {
      cryo = vm.berths.map(function (b) {
        return '<div class="berth real"><div><span class="name">' + esc(b.name) + "</span> " + stamp(b.id, true) + '<div class="chips">' + chip("ink", b.family) + " " + chip("ink", b.district) + " " + chip("warn", "FROZEN") + "</div></div>"
          + '<p class="footnote">' + esc(b.memo) + '</p><div class="kvs"><div class="kv"><span class="k">revival predicate</span><span class="v">' + esc(MISSING) + "</span></div></div></div>";
      }).join("");
      if (!vm.berths.length) {
        cryo += '<div class="empty">' + stardot("faint") + "<p>" + esc("Nothing frozen. " + RULES.empty_frames.cryochamber.milestone) + "</p>" + stamp(vm.cstamp, true) + "</div>";
      }
      if (vm.reserved) {
        cryo += '<div class="berth"><div><span class="eyebrow">Reserved berth</span><br><span class="name">' + esc(vm.reserved.id) + " · " + esc(vm.reserved.title) + "</span>"
          + '<div class="chips">' + chip("ink", vm.reserved.district) + " " + chip("empty", "pre-registered") + "</div></div>"
          + '<p class="footnote">Registered on the slate with a revival predicate before any test; it arrives here frozen, not dead, if its first verdict is conditional.</p>'
          + '<div class="kvs"><div class="kv"><span class="k">occupant</span><span class="v">none yet</span></div></div></div>';
      }
    }
    parts.push('<section class="tabpanel" id="cryochamber" role="tabpanel" data-tab="cryochamber" hidden>'
      + card({title: "Cryochamber", chips: [{tone: "ink", label: RULES.empty_frames.cryochamber.sub}], stamp: vm.cstamp,
        body: '<div class="card-body berths">' + cryo + "</div>",
        note: "Frozen is a conditional verdict with a written revival predicate: the strategy comes back only if that predicate is met, never by hand."})
      + "</section>");
    return parts.join("");
  }

  // ----------------------------------------------------------- Trading

  function tradingPage(vm) {
    var tr = vm.tributes;
    var parts = [];
    parts.push(titlebar({
      title: "Trading", state: "faint",
      chips: [{tone: "empty", label: "no pod live"}, {tone: "ink", label: VM.count(vm.drafts) + " drafts"}],
      right: ["Victors' Village and the Bench: live positions, paper positions, and what every fill cost."],
      stamp: vm.stamp
    }));
    parts.push(card({dashed: true, body: '<div class="empty empty--row">' + stardot("faint", "sm") + "<p>" + esc(vm.sentence) + "</p>" + stamp("RULES §6 · SPEC §18", true) + "</div>"}));
    var books = vm.books.map(function (b) {
      return card({title: b.title, chips: [{tone: b.key === "live" ? "empty" : "ink", label: b.chip}], stamp: b.stamp,
        body: '<div class="chart" aria-label="' + esc(b.title) + ' equity curve"><span class="ax-y"></span><span class="ax-x"></span><span class="ax-mid"></span>'
          + '<span class="lab top">+</span><span class="lab mid">' + esc(b.axis_mid) + '</span><span class="lab bot">−</span>'
          + '<div class="empty">' + stardot("faint", "sm") + "<p>no equity curve — " + esc(b.pnl) + "</p></div></div>"
          + trow(['<span class="label">position</span>', '<span class="label r">qty</span>', '<span class="label r">mark</span>', '<span class="label r">P&amp;L</span>'], "1fr 70px 90px 90px", "trow--head")
          + absentRow("empty", "", b.key === "live" ? "No live position. Lights at the first fill, after Phase 4 acceptance." : "No paper position. Lights at trial #1.")});
    }).join("");
    parts.push('<div class="grid grid--2">' + books + "</div>");
    var attr = vm.attribution.map(function (a) {
      return trow(['<span><span class="name">' + esc(a.label) + '</span><span class="sub">' + esc(a.note) + "</span></span>",
        '<span class="v v--empty r">' + esc(MISSING) + "</span>", '<span class="v v--empty r">' + esc(MISSING) + "</span>"], "1fr 110px 110px", a.total ? "trow--total" : "trow--hover");
    }).join("");
    var filters = vm.filters.map(function (g) {
      return '<div class="filtergroup"><span class="label">' + esc(g.label) + '</span><div class="filters" data-list="tx-list">' + g.opts.map(function (o, i) {
        return '<button class="filter" type="button" aria-pressed="' + (i === 0 ? "true" : "false") + '" data-key="' + (i === 0 ? "all" : esc(g.key)) + '" data-val="' + esc(i === 0 ? "" : o) + '">' + esc(o) + "</button>";
      }).join("") + "</div></div>";
    }).join("");
    parts.push('<div class="grid grid--2">'
      + card({title: "Attribution", chips: [{tone: "ink", label: "per fill"}], stamp: vm.stamp,
        body: trow(['<span class="label">component</span>', '<span class="label r">live</span>', '<span class="label r">paper</span>'], "1fr 110px 110px", "trow--head") + attr,
        note: "Gross alpha minus fees, slippage and funding is what actually reached the account. Every cell is an em dash until a fill exists."})
      + card({title: "Risk limits & states", stamp: "risk.yaml · not armed",
        body: '<div class="card-body">' + vm.limits.map(function (l) {
          return '<div class="kv"><span class="k">' + esc(l.label) + '</span><span class="v v--empty">' + esc(MISSING) + " of " + esc(MISSING) + '</span></div><div class="usage"></div>';
        }).join("") + "</div>" + vm.states.map(function (s) {
          return trow(['<span><span class="name">' + esc(s.label) + '</span><span class="sub">' + esc(s.note) + "</span></span>",
            '<span class="v v--empty r">' + esc(s.value) + "</span>", stamp(s.stamp, true)], "1fr auto 80px", "trow--hover");
        }).join(""),
        note: "Limits live in risk.yaml and change only by human instruction recorded in DECISIONS.md. Nothing on this page can arm a pod."})
      + "</div>");
    parts.push(card({title: "All-time transactions", chips: [{tone: "ink", label: VM.count(0)}], stamp: vm.stamp,
      body: '<div class="filterbar">' + filters + "</div>"
        + trow(['<span class="label">date</span>', '<span class="label">strategy</span>', '<span class="label">book</span>', '<span class="label">side</span>',
          '<span class="label r">qty</span>', '<span class="label r">price</span>', '<span class="label r">fees</span>'], "150px 1.4fr 80px 60px 80px 100px 90px", "trow--head")
        + '<div id="tx-list">' + absentRow("empty", "", "No transaction yet — the first fill writes the first row.") + "</div>"}));
    return parts.join("");
  }

  return {
    chip: chip,
    term: term,
    glossaryList: glossaryList,
    freshnessBanner: freshnessBanner,
    stateBlock: stateBlock,
    liveButEmpty: liveButEmpty,
    section: section,
    ringSvg: ringSvg,
    meterSvg: meterSvg,
    tileHtml: tileHtml,
    cockpitStrip: cockpitStrip,
    arenaSection: arenaSection,
    arenaHero: arenaHero,
    arenaLegendSection: arenaLegendSection,
    incidentsSection: incidentsSection,
    tributeCard: tributeCard,
    tributesSection: tributesSection,
    calibrationSection: calibrationSection,
    fillsimSection: fillsimSection,
    safeguardsSection: safeguardsSection,
    emptyFrameSection: emptyFrameSection,
    provenanceFooter: provenanceFooter,
    stardot: stardot,
    stamp: stamp,
    sky: sky,
    topbar: topbar,
    titlebar: titlebar,
    quantbot: quantbot,
    absent: absent,
    card: card,
    atlasPage: atlasPage,
    atlasSvg: atlasSvg,
    scoreboardHtml: scoreboardHtml,
    ledgerPage: ledgerPage,
    researchPage: researchPage,
    dataPage: dataPageHtml,
    testingPage: testingPage,
    graveyardPage: graveyardPage,
    tradingPage: tradingPage
  };
});
