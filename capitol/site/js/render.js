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
    provenanceFooter: provenanceFooter
  };
});
