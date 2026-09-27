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

  /** SPEC §11 factor attribution for one tribute card: alpha vs. beta (R²),
   * the largest exposure, and the repackaged-beta flag — or the honest
   * reason there is nothing to show yet (D-010: a report, never a verdict
   * input, so its absence says nothing about the verdict itself). */
  function factorAttributionHtml(factorsVm, tributeId) {
    if (!factorsVm || factorsVm.state === "unavailable" || factorsVm.state === "unknown") {
      return '<div class="fa fa--unread">' + GLYPH_UNAVAILABLE + " factor attribution "
        + esc(factorsVm ? (factorsVm.note || "could not be read") : "could not be read") + "</div>";
    }
    var card = factorsVm.byTribute ? factorsVm.byTribute[tributeId] : null;
    if (!card) {
      return '<div class="fa fa--empty"><p class="none">' + esc(MISSING)
        + " no factor attribution yet — it runs after this tribute's verdict "
        + "(SPEC §11). Not run is not the same as failed.</p></div>";
    }
    if (!card.ran) {
      return '<div class="fa fa--empty"><p class="none">' + esc(MISSING)
        + " factor attribution ran and could not compute a result: "
        + esc(card.error || "no reason given") + "</p></div>";
    }
    var betaBar = card.r_squared_pct === null
      ? '<span class="bar-unknown">' + esc(MISSING) + "</span>"
      : '<span class="bar"><span class="bar-fill" style="width:' + card.r_squared_pct + '%"></span></span>';
    var repackaged = card.is_repackaged_beta
      ? chip("warn", "mostly known factors")
      : chip("ok", "not dominated by known factors");
    return '<div class="fa">'
      + '<h4 class="card-sub">Factor attribution — ' + esc(RULES.glossary["factor attribution"] || "alpha vs. known-factor beta") + "</h4>"
      + '<div class="fa-row"><span class="k">alpha vs. beta (R² to market/size/momentum/carry)</span>'
      + betaBar + '<span class="v">R² ' + esc(card.r_squared) + "</span></div>"
      + '<div class="kvs">'
      + '<div class="kv"><span class="k">alpha (per period)</span><span class="v">' + esc(card.alpha) + "</span></div>"
      + '<div class="kv"><span class="k">largest exposure</span><span class="v">'
      + esc(card.largest_exposure ? card.largest_exposure.name + " (" + card.largest_exposure.value + ")" : MISSING)
      + "</span></div>"
      + '<div class="kv"><span class="k">periods</span><span class="v">' + esc(card.n_periods) + "</span></div>"
      + "</div>"
      + '<div class="fa-foot">' + repackaged + "</div>"
      + "</div>";
  }

  function tributeCard(c, factorsVm) {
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
      + factorAttributionHtml(factorsVm, c.id)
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

  function tributesSection(vm, factorsVm) {
    var inner = vm.cards.length
      ? '<div class="cards">' + vm.cards.map(function (c) { return tributeCard(c, factorsVm); }).join("") + "</div>"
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

  // ---------------------------------------------------------- observatory

  function regimeBlockHtml(vm) {
    var r = vm.regime;
    var head = "<h3>Current regime</h3>";
    if (r.state !== "live") {
      return head + stateBlock(r.state, r.note, "");
    }
    return head
      + '<div class="obs-regime">'
      + '<div class="obs-regime-head">' + chip(r.label_tone, r.label) + "</div>"
      + '<p class="obs-regime-plain">' + esc(r.label_plain) + "</p>"
      + '<div class="kvs">'
      + '<div class="kv"><span class="k">confidence</span><span class="v">' + esc(r.confidence) + "</span></div>"
      + '<div class="kv"><span class="k">as of</span><span class="v">' + esc(r.as_of) + "</span></div>"
      + "</div>"
      + meterSvg(r.confidence_fraction, r.label_tone)
      + '<p class="footnote">' + esc(r.explanation) + "</p>"
      + "</div>";
  }

  function hysteresisBlockHtml(vm) {
    var h = vm.hysteresis;
    var head = "<h3>Hysteresis gate</h3><p class=\"lede\">" + term("hysteresis") + "</p>";
    if (h.state !== "live") {
      return head + stateBlock(h.state, h.note, "");
    }
    var gaugeTone = h.eligible ? "ok" : "warn";
    var gaugeText = (h.days_persisted !== null && h.persistence_days_required !== null)
      ? h.days_persisted + " / " + h.persistence_days_required + " days persisted"
      : MISSING;
    return head
      + '<div class="obs-gauge">'
      + ringSvg(h.fraction, gaugeTone)
      + '<div class="obs-gauge-text">'
      + '<p class="obs-gauge-days">' + esc(gaugeText) + "</p>"
      + "<p>" + chip(h.eligible ? "ok" : "neutral",
        h.eligible ? "ELIGIBLE FOR A TILT" : "NOT YET ELIGIBLE") + "</p>"
      + "</div></div>"
      + '<p class="footnote">' + esc(h.reason) + "</p>"
      + (h.earliest_persistence_met_date !== MISSING
        ? '<p class="footnote">Earliest the persistence rule alone could be satisfied: '
          + esc(h.earliest_persistence_met_date)
          + " (assumes the regime holds every remaining day — not a trading-calendar-exact date).</p>"
        : "")
      + '<p class="footnote">Rotation cap: ' + esc(h.min_days_between_rotations)
      + " days between structural rotations. This reading assumes no prior positioning, so it "
      + "cannot evaluate the cap half of the gate — only the persistence half.</p>";
  }

  function tiltTableBlockHtml(vm) {
    var tt = vm.tilt_table;
    if (!tt.rows.length) { return ""; }
    var rows = tt.rows.map(function (r) {
      return "<tr><th scope=\"row\">" + esc(r.regime) + "</th><td>" + esc(r.gross) + "</td><td>"
        + esc(r.family_tilts) + "</td></tr>";
    }).join("");
    return "<h3>RULES §5 tilt table</h3>"
      + (tt.is_placeholder
        ? '<p class="obs-placeholder">' + esc(tt.placeholder_note || "placeholder numbers")
          + " — every figure below is provisional until a Phase 7 amendment finalises it.</p>"
        : "")
      + '<div class="table-scroll"><table class="trail">'
      + "<thead><tr><th>regime</th><th>gross</th><th>family tilts</th></tr></thead>"
      + "<tbody>" + rows + "</tbody></table></div>"
      + (tt.hysteresis_text ? '<p class="footnote">' + esc(tt.hysteresis_text) + "</p>" : "");
  }

  /** The two equity curves, hand-drawn as inline SVG polylines — no library. */
  function cfChartSvg(series) {
    var w = 560, h = 160, pad = 24;
    var dyn = series.map(function (r) { return r.dynamic_equity; });
    var sta = series.map(function (r) { return r.static_equity; });
    var all = dyn.concat(sta).filter(function (v) { return v !== null; });
    if (!all.length) { return ""; }
    var min = Math.min.apply(null, all);
    var max = Math.max.apply(null, all);
    if (min === max) { min -= 1; max += 1; }
    function px(i) { return pad + (i / Math.max(1, series.length - 1)) * (w - 2 * pad); }
    function py(v) { return h - pad - ((v - min) / (max - min)) * (h - 2 * pad); }
    function pathFor(values) {
      var pts = [];
      for (var i = 0; i < values.length; i++) {
        if (values[i] === null) { continue; }
        pts.push(px(i).toFixed(1) + "," + py(values[i]).toFixed(1));
      }
      return pts.join(" ");
    }
    return '<svg class="cf-chart" viewBox="0 0 ' + w + " " + h
      + '" role="img" aria-label="dynamic versus static equity curves">'
      + '<polyline class="cf-line cf-line--static" points="' + esc(pathFor(sta)) + '"/>'
      + '<polyline class="cf-line cf-line--dynamic" points="' + esc(pathFor(dyn)) + '"/>'
      + "</svg>";
  }

  function counterfactualBlockHtml(vm) {
    var cf = vm.counterfactual;
    var head = "<h3>Dynamic vs static counterfactual</h3>";
    if (cf.state !== "live") {
      return head + stateBlock(cf.state, cf.note, "");
    }
    if (!cf.series.length) {
      return head + '<p class="footnote">The counterfactual journal is live and holds no rows yet.</p>';
    }
    var rows = cf.series.map(function (r) {
      return "<tr><td>" + esc(r.known_ts) + "</td><td>"
        + (r.dynamic_equity === null ? esc(MISSING) : r.dynamic_equity.toFixed(4)) + "</td><td>"
        + (r.static_equity === null ? esc(MISSING) : r.static_equity.toFixed(4)) + "</td><td>"
        + (r.gap === null ? esc(MISSING) : r.gap.toFixed(4)) + "</td></tr>";
    }).join("");
    return head
      + cfChartSvg(cf.series)
      + '<div class="cf-legend"><span class="cf-swatch cf-swatch--dynamic"></span>Dynamic (regime-aware)'
      + '<span class="cf-swatch cf-swatch--static"></span>Static equal-risk</div>'
      + '<p class="cf-gap">Gap (dynamic − static), latest point: <span class="mono">'
      + esc(cf.gap) + "</span></p>"
      + '<button class="row-expand" type="button" aria-expanded="false" aria-controls="obs-cf-body">'
      + 'Show every point <span class="chev" aria-hidden="true">▾</span></button>'
      + '<div class="ac-body" id="obs-cf-body" hidden>'
      + '<div class="table-scroll"><table class="trail"><thead><tr><th>known ts</th>'
      + "<th>dynamic equity</th><th>static equity</th><th>gap</th></tr></thead><tbody>" + rows
      + "</tbody></table></div></div>";
  }

  function observatorySection(vm) {
    var inner = '<p class="lede">' + term("dynamic-vs-static counterfactual") + "</p>"
      + regimeBlockHtml(vm)
      + hysteresisBlockHtml(vm)
      + tiltTableBlockHtml(vm)
      + counterfactualBlockHtml(vm)
      + liveButEmpty(vm.state, vm.tilt_table.rows.length, "tilt table rows")
      + stateBlock(vm.state, vm.note, "");
    return section("observatory", "The Observatory",
      "regime rotation, hysteresis and the mandatory dynamic-vs-static line (SPEC §11)", inner);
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

  // ------------------------------------------------------- the alert chip
  //
  // The operator's ask: know that something needs fixing without opening the
  // repository or a terminal. So the chip is on EVERY page, desktop and phone,
  // in the chrome rather than in a card — a card can be scrolled past. It says
  // the worst thing currently true in three words and carries the count; the
  // Data page holds the detail, one tap away, and the chip links straight to
  // it. `unknown` is its own tone and its own word: a board that could not be
  // read must never read as all clear.

  function alertChip(a, compact) {
    if (!a) { return ""; }
    var count = a.state === "blocking" ? a.blocking : (a.state === "warn" ? a.warn : 0);
    var label = a.word + (count > 0 ? " · " + count : "");
    var title = a.state === "clear" ? a.sentence
      : (a.state === "unknown" ? a.sentence
        : count + (count === 1 ? " thing needs" : " things need") + " your attention — open the Data page for what and where");
    return '<a class="alertchip alertchip--' + esc(a.tone) + (compact ? " alertchip--sm" : "")
      + '" href="data.html#alerts" title="' + esc(title) + '" aria-label="Alerts: ' + esc(label) + '">'
      + '<span class="alertchip-dot" aria-hidden="true"></span>'
      + '<span class="alertchip-word">' + esc(label) + "</span></a>";
  }

  /** The full board: every alert, what it means, and what to do about it. */
  function alertBoard(a) {
    if (!a) { return ""; }
    if (!a.readable) {
      return section("alerts", "Alerts", "",
        stateBlock("unavailable", a.note || a.sentence, a.stamp));
    }
    if (!a.items.length) {
      return section("alerts", "Alerts", "",
        '<div class="alert-clear">' + stardot("ok") + "<p>" + esc(a.sentence) + "</p>"
        + stamp(a.stamp, true) + "</div>");
    }
    var rows = a.items.map(function (it) {
      var tone = RULES.alert_tones[it.severity] || "warn";
      return '<li class="alert alert--' + esc(tone) + '">'
        + '<div class="alert-head">' + stardot(tone)
        + '<span class="alert-title">' + esc(it.title) + "</span>"
        + '<span class="alert-where">' + esc(it.where) + "</span></div>"
        + '<p class="alert-means">' + esc(it.means) + "</p>"
        + '<p class="alert-do"><span class="alert-do-label">Do:</span> ' + esc(it.do) + "</p>"
        + (it.detail && it.detail.length
          ? '<ul class="alert-detail">' + it.detail.map(function (d) {
            return "<li>" + esc(d) + "</li>";
          }).join("") + "</ul>"
          : "")
        + "</li>";
    }).join("");
    var sub = a.blocking + (a.blocking === 1 ? " blocking" : " blocking") + " · " + a.warn + " to watch";
    return section("alerts", "Alerts", sub,
      '<ul class="alerts">' + rows + "</ul>" + stamp(a.stamp, true));
  }

  function topbar(fresh, here, alertVm) {
    return '<header class="topbar">'
      + '<nav class="crumbs" aria-label="You are here">'
      + '<a href="index.html">Atlas</a>'
      + '<span class="crumb-sep" aria-hidden="true"></span>'
      + '<span class="crumb-here" aria-current="page">' + esc(here) + "</span>"
      + "</nav>"
      + '<div class="topbar-right">' + alertChip(alertVm, true) + freshnessBanner(fresh) + "</div>"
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
  // A faithful port of Atlas.dc.html (the operator's Claude Design canvas,
  // project "The Commonwealth Atlas review"): the same geometry, type,
  // colours and copy. Only three things differ from the canvas, on purpose:
  // every number is a snapshot value or a RULE (the canvas carried
  // placeholders); a source that could not be read shows ⊘; text never
  // drops below 11px (D-140).
  //
  // The canvas drew two fixed frames (1440×900, 390×844). The stage here is
  // fluid (D-147): it fills the viewport, the chrome (scoreboard, wordmark,
  // Quantbot) anchors to the screen edges at its natural size, and only the
  // orrery — dial, doors, spokes — scales. Every position below is written
  // against three CSS variables the boot script sets from the real viewport
  // (--cx, --cy, --k), so a resize moves the stage without re-rendering it
  // and the type never scales. On a 1440×900 viewport the result is the
  // canvas, pixel for pixel.

  var DEG = Math.PI / 180;
  var ATLAS_DESK = {ring: 160, destR: 330, dial: 360, haze: 760, letterR: 180};
  var ATLAS_PHONE = {ring: 102, destR: 140, dial: 230, haze: 460, letterR: 118};
  var DEST_ANGLES = [180, 128.57, 77.14, 25.71, -25.71, -77.14, -128.57];
  var DEST_ANGLES_PHONE = [167.14, 115.71, 64.29, 12.86, -38.57, -90, -141.43];

  /** "calc(var(--cx) + var(--k) * 12.3px - 8px)" — a stage coordinate; the
   *  fixed part, if any, starts with its own operator. */
  function cv(axis, units, fixed) {
    var out = "calc(var(--" + axis + ") + var(--k) * " + f1(units) + "px";
    if (fixed) { out += " " + fixed; }
    return out + ")";
  }

  /** The canvas's own star generator (LCG seed 11): the same sky, exactly. */
  function atlasStars() {
    var s = 11;
    function rnd() { s = (s * 16807) % 2147483647; return s / 2147483647; }
    function mk(n) {
      var out = [];
      for (var i = 0; i < n; i++) {
        out.push({x: (rnd() * 100).toFixed(2), y: (rnd() * 100).toFixed(2),
          sz: rnd() < 0.25 ? 2 : 1, op: (0.07 + rnd() * 0.13).toFixed(2)});
      }
      return out;
    }
    return {desk: mk(64), phone: mk(44)};
  }
  function starsHtml(list) {
    return list.map(function (st) {
      return '<i class="astar" style="left:' + st.x + "%;top:" + st.y + "%;width:" + st.sz + "px;height:" + st.sz
        + "px;opacity:" + st.op + '"></i>';
    }).join("");
  }
  function ticksPath() {
    var t = "";
    for (var i = 0; i < 72; i++) {
      var a = i * 5 * DEG, r1 = i % 6 ? 152 : 145;
      t += "M" + (180 + r1 * Math.cos(a)).toFixed(2) + " " + (180 + r1 * Math.sin(a)).toFixed(2)
        + "L" + (180 + 160 * Math.cos(a)).toFixed(2) + " " + (180 + 160 * Math.sin(a)).toFixed(2);
    }
    return t;
  }
  // the arc widens when the orrery shrinks below the canvas (--ks = min(k, 1))
  // so eighteen letters at a fixed 13px never crowd a smaller ring
  function lettersHtml(radius, cls) {
    var word = "COMMONWEALTH ATLAS";
    var out = "";
    for (var i = 0; i < word.length; i++) {
      var ch = word.charAt(i) === " " ? "&nbsp;" : word.charAt(i);
      out += '<span class="' + cls + '" style="transform:rotate(calc(' + ((i - 8.5) * 5.4).toFixed(1)
        + "deg / var(--ks, 1))) translateY(calc(-" + radius + 'px * var(--k, 1)))">' + ch + "</span>";
    }
    return out;
  }
  function f1(n) { return n.toFixed(1); }

  /** One stage's door positions and spokes (the canvas's layout()), every
   *  coordinate a calc() on --cx/--cy/--k so the boot script lays the stage
   *  out by setting three variables. */
  function atlasLayout(vm, G, phone) {
    var angles = phone ? DEST_ANGLES_PHONE : DEST_ANGLES;
    var spokes = [];
    var dests = vm.dests.map(function (d, i) {
      var ang = angles[i] === undefined ? 180 - i * 360 / vm.dests.length : angles[i];
      var c = Math.cos(ang * DEG), s = Math.sin(ang * DEG);
      var ux = G.destR * c, uy = G.destR * s;            // the dot, in canvas units
      // spoke: from just outside the ring to just short of the dot
      spokes.push('<i class="spoke" data-i="' + i + '" style="left:var(--cx);top:var(--cy);width:calc(var(--k) * '
        + f1(G.destR - G.ring - 22) + "px);transform:rotate(" + f1(ang) + "deg) translateX(calc(var(--k) * "
        + f1(G.ring + 8) + 'px))"></i>');
      var pos, align = "center", lty = "none";
      if (phone) {
        // the label box is kept inside the stage's side margins
        pos = "left:clamp(8px, calc(var(--cx) + var(--k) * " + f1(ux) + "px - var(--lw) / 2), calc(var(--sw) - 8px - var(--lw)));width:var(--lw);top:"
          + (s < 0 ? cv("cy", uy, "- 14px") : cv("cy", uy, "+ 14px"));
        if (s < 0) { lty = "translateY(-100%)"; }
      } else {
        var ax = ux + 24 * c, ay = uy + 24 * s;
        if (c > 0.35) { pos = "left:" + cv("cx", ax) + ";width:var(--lw);top:" + cv("cy", ay); align = "left"; lty = "translateY(-50%)"; }
        else if (c < -0.35) {
          // right-aligned labels hang from their right edge and give up
          // width rather than run into the scoreboard column (420 + 8)
          pos = "right:calc(0px - var(--cx) - var(--k) * " + f1(ax) + "px);width:min(var(--lw), calc(var(--cx) + var(--k) * " + f1(ax) + "px - 428px));top:" + cv("cy", ay);
          align = "right"; lty = "translateY(-50%)";
        }
        else if (s < 0) { pos = "left:" + cv("cx", ax, "- var(--lw) / 2") + ";width:var(--lw);top:" + cv("cy", ay); lty = "translateY(-100%)"; }
        else { pos = "left:" + cv("cx", ax, "- var(--lw) / 2") + ";width:var(--lw);top:" + cv("cy", ay); }
      }
      return {d: d, i: i, ang: ang, x: cv("cx", ux), y: cv("cy", uy), gx: cv("cx", ux, "+ 8px"), gy: cv("cy", uy, "- 16px"),
        pos: pos, align: align, lty: lty};
    });
    return {dests: dests, spokes: spokes.join("")};
  }

  function doorsHtml(layout, phone) {
    return layout.dests.map(function (p) {
      var d = p.d;
      var sub = d.sub;
      return '<a class="dest dest--' + esc(d.state) + '" href="' + esc(d.href) + '" data-dest="' + esc(d.id)
        + '" data-angle="' + f1(p.ang) + '" data-label="' + esc(d.label) + '" aria-label="' + esc(d.label + " — " + sub)
        + '" style="--i:' + p.i + '">'
        + '<span class="dot" style="left:' + p.x + ";top:" + p.y + ';animation-delay:' + (p.i * 0.9).toFixed(1) + 's"></span>'
        + (d.state === "unavailable" ? '<span class="glyph" style="left:' + p.gx + ";top:" + p.gy + '">' + GLYPH_UNAVAILABLE + "</span>" : "")
        + '<span class="lab" style="' + p.pos + ";text-align:" + p.align
        + ";transform:" + p.lty + '"><span class="name">' + esc(d.label) + "</span>"
        + '<span class="sub"' + (phone ? ' hidden' : "") + ">" + esc(sub) + "</span></span>"
        + "</a>";
    }).join("");
  }

  function dialHtml(vm, G, phone) {
    var d = vm.dial;
    var size = G.dial;
    var needleW = phone ? 5 : 6, hub = phone ? 10 : 12;
    var short = "ledger · " + d.asof_short, long = "accounts + ledger · as of " + d.asof_short;
    return '<div class="dial' + (phone ? " dial--phone" : "") + '" style="left:' + cv("cx", -size / 2) + ";top:" + cv("cy", -size / 2)
      + ";width:calc(var(--k) * " + size + "px);height:calc(var(--k) * " + size + 'px)">'
      + '<svg viewBox="0 0 360 360" aria-hidden="true"><circle class="ring-glow" cx="180" cy="180" r="160"/>'
      + '<circle class="ring-face" cx="180" cy="180" r="140"/><path class="ring-ticks" d="' + ticksPath() + '"/></svg>'
      + '<span class="needle" style="left:calc(50% - ' + (needleW / 2) + "px);top:" + (40 / 360 * 100).toFixed(2) + "%;width:" + needleW + "px;height:" + (140 / 360 * 100).toFixed(2) + '%" data-rest="-90"></span>'
      + '<span class="needle-glow" style="left:calc(50% - ' + (needleW / 2) + "px);top:" + (40 / 360 * 100).toFixed(2) + "%;width:" + needleW + "px;height:" + (140 / 360 * 100).toFixed(2) + '%"></span>'
      + '<span class="hub" style="left:calc(50% - ' + (hub / 2) + "px);top:calc(50% - " + (hub / 2) + "px);width:" + hub + "px;height:" + hub + 'px"></span>'
      + '<span class="letters" aria-hidden="true">' + lettersHtml(G.letterR, "letter") + "</span>"
      + '<div class="dial-centre">'
      + '<span class="dial-eyebrow">Money in the system</span>'
      + '<span class="dial-row"><span class="dial-money ' + esc(d.money_tone) + '">' + (d.money_tone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(d.money)
      + '</span><span class="dial-delta ' + esc(d.delta_tone) + '">' + (d.delta_tone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(d.delta) + "</span></span>"
      + '<button class="dial-open" type="button" aria-expanded="false" aria-controls="' + (phone ? "sheet" : "brk") + '" aria-label="Where the money is">▾</button>'
      + (phone
        ? '<span class="dial-stamp">' + esc(short) + "</span>"
        : '<span class="dial-stamp"><span class="stamp-long">' + esc(long) + '</span><span class="stamp-short">' + esc(short) + "</span></span>")
      + "</div></div>";
  }

  function scoreChips(b) {
    return b.filters.map(function (f, i) {
      var key = f === "All" ? "all" : (/^D\d$/.test(f) ? "district" : "book");
      var val = f === "All" ? "" : (key === "book" ? f.toLowerCase() : f);
      return '<button class="filter" type="button" aria-pressed="' + (i === 0 ? "true" : "false")
        + '" data-key="' + key + '" data-val="' + esc(val) + '">' + esc(f) + "</button>";
    }).join("");
  }
  function scoreRows(b, prefix, sheet) {
    return b.rows.map(function (r, i) {
      var head = '<div class="sb-head"><div class="left"><span class="name">' + esc(r.name) + "</span>"
        + '<div class="chips">' + r.chips.map(function (c) { return '<span class="sbchip">' + esc(c) + "</span>"; }).join("") + "</div></div>"
        + '<div class="right"><span class="rec">' + esc(r.record) + '</span><span class="rstamp">ledger · as of '
        + esc(b.asof_short) + (sheet ? "" : ' <span class="chev">▾</span>') + "</span></div></div>";
      if (sheet) { return '<div class="sb-row" data-book="' + esc(r.book) + '" data-district="' + esc(r.district) + '">' + head + "</div>"; }
      return '<div class="sb-row" data-book="' + esc(r.book) + '" data-district="' + esc(r.district) + '">'
        + '<button class="row-expand" type="button" aria-expanded="false" aria-controls="' + prefix + i + '">' + head + "</button>"
        + '<div class="row-body" id="' + prefix + i + '" hidden>'
        + '<div class="kvline"><span class="k">Open positions</span><span class="v">' + esc(r.positions) + "</span></div>"
        + '<div class="kvline"><span class="k">Shadow book</span><span class="v">' + esc(r.shadow) + "</span></div>"
        + '<a class="btn-dashed" href="trading.html">All transactions · ' + esc(VM.count(r.tx)) + "</a>"
        + "</div></div>";
    }).join("");
  }
  function scoreEmpty(b) {
    if (b.rows.length) { return ""; }
    if (b.state === "unavailable" || b.state === "unknown") { return stateBlock(b.state, b.note, ""); }
    return '<p class="sb-empty" data-empty="all">No tribute is registered yet · the board fills at the first registered tribute</p>';
  }
  var FILTER_EMPTY = {live: "No live strategies · awaits first deployment", paper: "No paper strategies · awaits first shadow run"};

  function scoreboardHtml(b) {
    return '<aside class="score" id="scoreboard" aria-label="Scoreboard">'
      + '<div class="sb-top"><span class="sb-title">Scoreboard</span><span class="stamp">' + esc(b.stamp) + "</span></div>"
      + '<div class="filters" data-list="sb-list" aria-label="Filter strategies">' + scoreChips(b) + "</div>"
      + '<div class="sb-list" id="sb-list">' + scoreRows(b, "sb-body-", false) + scoreEmpty(b)
      + '<p class="sb-empty sb-empty--filter" hidden></p>' + liveButEmpty(b.state, b.rows.length, "tributes") + "</div>"
      + '<p class="sb-foot">' + esc(b.foot) + "</p>"
      + "</aside>";
  }

  var BREAK_NOTES = {
    "Deposited": "cash moved into trading accounts",
    "Trading P&L": "live, after fees & slippage · awaits first fill",
    "Running costs": "VPS, data, operations API",
    "All-time up/down": "deposited + P&L − costs"
  };
  function breakRows(d, big) {
    return d.rows.map(function (r) {
      return '<div class="brk-row"><div><span class="l">' + esc(r.label) + '</span><span class="n">' + esc(BREAK_NOTES[r.label] || r.note)
        + '</span></div><span class="v ' + esc(r.tone) + '">' + (r.tone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(r.value) + "</span></div>";
    }).join("");
  }
  function breakdownHtml(d) {
    return '<div class="brk" id="brk" hidden>'
      + '<div class="brk-head"><span class="brk-title">Where the money is</span><span class="stamp">ledger · ' + esc(d.asof_short) + "</span></div>"
      + breakRows(d)
      + ((d.spend_state === "unavailable" || d.spend_state === "unknown") ? stateBlock(d.spend_state, d.spend_note, "") : "")
      + "</div>";
  }

  var QB_COPY = "Quantbot is not connected yet (Track CB is not built). When it is: ask about a strategy, a gate or a ledger line — every answer carries its source · as of stamp.";
  function quantbotBody(phone) {
    return '<div class="qb-log" id="qb-log' + (phone ? "-p" : "") + '" aria-live="polite">'
      + '<span class="qb-dot"></span><p>' + QB_COPY + "</p>"
      + '<span class="qb-ro">read-only · cannot place or change orders · nothing here can move capital</span></div>'
      + '<form class="qb-in" data-log="qb-log' + (phone ? "-p" : "") + '"><label class="sr-only" for="qb-input' + (phone ? "-p" : "") + '">Ask Quantbot</label>'
      + '<input id="qb-input' + (phone ? "-p" : "") + '" type="text" autocomplete="off" placeholder="Ask Quantbot"></form>';
  }
  function quantbot() {
    return '<div class="qb" id="qb">'
      + '<section class="qb-panel" id="qb-panel" role="dialog" aria-label="Quantbot" hidden>'
      + '<header class="qb-head"><span class="qb-lit"></span><b>Quantbot</b>'
      + '<button class="qb-close" type="button">close</button></header>'
      + quantbotBody(false) + "</section>"
      + '<button class="qb-pill" id="qb-pill" type="button" aria-expanded="false" aria-controls="qb-panel"><span class="qb-lit qb-lit--sm"></span>Quantbot</button>'
      + "</div>";
  }

  function sheetHtml(b, d) {
    return '<div class="scrim" id="sheet-scrim" hidden></div>'
      + '<section class="sheet" id="sheet" role="dialog" aria-label="Scoreboard" hidden data-sheet="">'
      + '<header class="sheet-head"><span class="sheet-title" id="sheet-title">Scoreboard</span>'
      + '<button class="sheet-close" type="button">close</button></header>'
      + '<div class="sheet-body" data-sheet="score">'
      + '<div class="filters filters--scroll" data-list="sheet-list">' + scoreChips(b) + "</div>"
      + '<div class="sheet-list" id="sheet-list">' + scoreRows(b, "sheet-body-", true) + scoreEmpty(b)
      + '<p class="sb-empty sb-empty--filter" hidden></p></div>'
      + '<p class="sb-foot">' + esc(b.foot) + "</p></div>"
      + '<div class="sheet-body sheet-body--brk" data-sheet="break" hidden>' + breakRows(d) + '<span class="stamp">ledger · as of ' + esc(d.asof_short) + "</span></div>"
      + '<div class="sheet-body sheet-body--bot" data-sheet="bot" hidden>' + quantbotBody(true) + "</div>"
      + "</section>";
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
      + '<p class="footnote">The dial reads ' + esc(vm.dial.money) + " in the system and " + esc(vm.dial.delta)
      + " all-time: nothing is deposited before Phase 4 acceptance (RULES §6), no trades, and the running "
      + "costs the ledger records. A faint door is a season about to start, not a broken page.</p>"
      + "</nav>";
  }

  function atlasPage(vm) {
    var stars = atlasStars();
    var G = ATLAS_DESK, P = ATLAS_PHONE;
    var desk = atlasLayout(vm, G, false), ph = atlasLayout(vm, P, true);
    var b = vm.board;
    b.asof_short = vm.dial.asof_short;
    var deskStage = '<div class="atlas-stage atlas-stage--desktop" id="atlas-desk" data-ring="' + G.ring + '" data-dest="' + G.destR + '">'
      + starsHtml(stars.desk)
      + '<i class="haze" style="left:var(--cx);top:var(--cy);width:calc(var(--k) * ' + G.haze + "px);height:calc(var(--k) * " + G.haze + 'px)"></i>'
      + desk.spokes
      + '<div class="wordmark"><span class="wm-name">The Commonwealth</span>' + freshnessBanner(vm.fresh)
      + alertChip(vm.alerts) + "</div>"
      + scoreboardHtml(b)
      + dialHtml(vm, G, false)
      + doorsHtml(desk, false)
      + breakdownHtml(vm.dial)
      + quantbot()
      + "</div>";
    var phoneStage = '<div class="atlas-stage atlas-stage--phone" id="atlas-phone" data-ring="' + P.ring + '" data-dest="' + P.destR + '">'
      + starsHtml(stars.phone)
      + '<i class="haze" style="left:var(--cx);top:var(--cy);width:calc(var(--k) * ' + P.haze + "px);height:calc(var(--k) * " + P.haze + 'px)"></i>'
      + ph.spokes
      // one freshness banner per page (the desktop wordmark carries it); the
      // phone bar repeats the same facts in the canvas's compact form
      + '<div class="ptop"><span class="wm-name">The Commonwealth</span><span class="freshness-mini freshness-mini--' + esc(vm.fresh.tone) + '">'
      + (vm.fresh.tone === "ok" ? "" : esc(vm.fresh.label) + " · ") + "snapshot " + esc(vm.fresh.age_text) + "</span>"
      + alertChip(vm.alerts, true) + "</div>"
      + '<button class="sb-bar" type="button" aria-controls="sheet" aria-expanded="false"><span><span class="t">Scoreboard</span><span class="s">'
      + esc(VM.count(b.rows.length)) + (b.rows.length === 1 ? " draft" : " drafts") + " · " + (b.active ? esc(VM.count(b.active)) + " active" : "no record") + '</span></span><span class="chev">▾</span></button>'
      + dialHtml(vm, P, true)
      + doorsHtml(ph, true)
      + '<button class="qb-pill qb-pill--phone" type="button" data-sheet="bot"><span class="qb-lit qb-lit--sm"></span>Quantbot</button>'
      + "</div>";
    return '<div class="atlas" id="atlas">' + deskStage + phoneStage
      + '<div class="sr-only" id="toast" role="status" aria-live="polite"></div>'
      + sheetHtml(b, vm.dial)
      + "</div>"
      + atlasLegend(vm);
  }

  // ------------------------------------------------------------ Ledger
  // A port of Ledger.dc.html: the canvas's three-column grid (spend by month,
  // standing subscriptions, the hardware gate spanning both rows, the
  // running-cost line with its line items), its card chrome, its gauge
  // geometry (r=104, stroke 10, twenty ticks at 18°) and its phone order.
  // The stage is not clipped at 900px — real data has more rows than a
  // mock — and every figure is a snapshot value; the canvas's own were
  // placeholders.

  function gaugeSvg(pct) {
    var r = 104, c = 2 * Math.PI * r;
    var ticks = "";
    for (var i = 0; i < 20; i++) {
      var a = i * 18 * DEG;
      ticks += "M" + f1(120 + 92 * Math.cos(a)) + " " + f1(120 + 92 * Math.sin(a))
        + "L" + f1(120 + 86 * Math.cos(a)) + " " + f1(120 + 86 * Math.sin(a));
    }
    return '<svg viewBox="0 0 240 240" aria-hidden="true">'
      + '<circle class="g-track" cx="120" cy="120" r="' + r + '"/>'
      + (pct === null
        ? '<circle class="g-unknown" cx="120" cy="120" r="' + r + '"/>'
        : '<circle class="g-fill" cx="120" cy="120" r="' + r + '" stroke-dasharray="'
          + f1(c * pct) + " " + f1(c) + '" transform="rotate(-90 120 120)"/>')
      + '<path class="g-ticks" d="' + ticks + '"/></svg>';
  }

  function cardHead(title, right, dot) {
    return '<div class="lcard-head">' + '<span class="lcard-dot' + (dot === "faint" ? " faint" : "") + '"></span>'
      + '<span class="lcard-title">' + esc(title) + '</span><span class="grow"></span>' + (right || "") + "</div>";
  }

  function ledgerPage(vm) {
    var sp = vm.spend;
    var unav = (sp.state === "unavailable" || sp.state === "unknown");
    var stamp = "ledger · as of " + vm.asof_short;

    // ---- spend by month
    var legend = sp.cats.map(function (c) {
      return '<span class="lg-cat"><i class="sw" style="opacity:' + c.op + '"></i>' + esc(c.label) + "</span>";
    }).join("");
    var bars = vm.bars.map(function (b) {
      var segs = b.segs.map(function (s) {
        return '<i class="seg" style="height:' + s.h + "px;opacity:" + s.op + '"></i>';
      }).join("");
      return '<div class="bar-col"><span class="amt' + (b.zero ? " zero" : "") + '">' + esc(b.text) + "</span>"
        + '<div class="stack' + (b.zero ? " zero" : "") + '" style="height:' + Math.max(b.h, 2) + 'px">' + segs + "</div>"
        + '<span class="mon' + (b.zero ? " zero" : "") + '">' + esc(b.label) + "</span></div>";
    }).join("");
    var catRows = sp.cats.map(function (c) {
      return '<div class="c"><i class="sw" style="opacity:' + c.op + '"></i>' + esc(c.label)
        + (c.running ? "" : ' <small>build · excluded from running costs (D-136)</small>') + "</div>"
        + '<div class="a">' + esc(c.text) + "</div>";
    }).join("");
    var monthsBody = sp.months.length
      ? '<div class="lg-cats">' + legend + "</div><div class=\"bars\">" + bars + "</div>"
        + '<div class="catrows">' + catRows + "</div>"
      : absent(sp.state, sp.note, "No ledger line yet. The first row in a ledger/<month>.md table lights this chart.", stamp);
    var monthsCard = '<section class="lcard lcard--months">'
      + cardHead("Spend by month", '<span class="lcard-num">' + esc(vm.all_time_text) + " all-time</span>",
        sp.months.length ? "lit" : "faint")
      + monthsBody
      + '<div class="lcard-foot">' + esc(stamp + (vm.window_label !== MISSING ? " · " + vm.window_label : "")) + "</div>"
      + "</section>";

    // ---- standing subscriptions
    var subs = vm.subscriptions;
    var known = (subs || []).filter(function (s) { return isFinite(s && s.amount_usd); });
    var fixed = known.reduce(function (a, s) { return a + s.amount_usd; }, 0);
    var subBody;
    if (unav) { subBody = stateBlock(sp.state, sp.note, ""); }
    else if (subs && subs.length) {
      subBody = '<div class="subrow subrow--head"><div>Service</div><div class="r">Monthly</div><div>Since</div><div class="r">State</div></div>'
        + subs.map(function (s) {
          var on = /^(ON|BUILT)$/i.test(VM.text(s.status));
          return '<div class="subrow"><div class="nm"><span class="n">' + esc(VM.text(s.name)) + "</span>"
            + '<span class="chips"><span class="sbchip">' + esc(VM.text(s.plan)) + "</span></span>"
            + '<span class="note">' + esc(VM.text(s.note)) + "</span></div>"
            + '<div class="r v">' + (isFinite(s.amount_usd) ? esc(VM.usd(s.amount_usd)) : esc(MISSING)) + "</div>"
            + '<div class="v v--dim">' + esc(s.since ? s.since : VM.text(s.plan)) + "</div>"
            + '<div class="r state"><i class="' + (on ? "on" : "off") + '"></i>' + esc(VM.text(s.status).toLowerCase()) + "</div></div>";
        }).join("");
    } else {
      subBody = absent(sp.state, sp.note,
        subs === null ? "No standing subscription is exported yet — the ledger README table feeds this list."
          : "No standing subscription. The first recurring line in the ledger lights this list.", stamp);
    }
    var subsCard = '<section class="lcard lcard--subs">'
      + cardHead("Standing subscriptions",
        '<span class="lcard-num">' + esc(known.length ? VM.usd(fixed) + " / month known" : MISSING) + "</span>",
        (subs && subs.length) ? "lit" : "faint")
      + subBody
      + '<div class="grow"></div><div class="lcard-foot">ledger/README.md · a plan with no dollar figure carries no amount, never a zero</div>'
      + "</section>";

    // ---- the hardware gate
    var g = vm.gate;
    var slots = g.slots.map(function (s) {
      return '<div class="gmonth' + (s.await ? " await" : "") + '"><div class="top"><span>' + esc(s.label)
        + "</span><span>" + esc(s.amount) + '</span></div><div class="track"><i style="width:' + s.pct + '%"></i></div>'
        + '<span class="n">' + esc(s.note) + "</span></div>";
    }).join("");
    var gateBody = unav
      ? stateBlock(sp.state, sp.note, "")
      : '<div class="gauge-wrap"><div class="gauge">' + gaugeSvg(g.pct)
        + '<div class="centre"><span class="g-eyebrow">LLM spend · ' + esc(g.latest_label) + "</span>"
        + '<span class="g-row"><span class="g-big">' + (g.pct === null ? GLYPH_UNAVAILABLE + " " + esc(g.value_text) : esc(g.value_text))
        + '</span><span class="g-of">/ ' + esc(g.threshold_text) + "</span></span>"
        + '<span class="g-pct">' + esc(g.pct_text) + "</span></div></div>"
        + '<p class="g-plain">The gate opens to dedicated hardware when LLM-run spend exceeds '
        + esc(g.threshold_text) + " in each of " + esc(VM.count(g.months_required)) + " consecutive months.</p></div>"
        + '<div class="gmonths-wrap"><span class="label">' + esc(VM.count(g.months_required)) + " months · " + esc(g.threshold_text) + " each</span>"
        + (slots ? '<div class="gmonths">' + slots + "</div>"
          : '<p class="footnote">No month on record yet — the slots appear with the first ledger line.</p>') + "</div>"
        + '<div class="gate-foot"><span>Gate status</span><span class="gs"><i></i>'
        + esc((g.streak === null ? MISSING : VM.count(g.streak)) + " of " + VM.count(g.months_required) + " months cleared") + "</span></div>";
    var gateCard = '<section class="lcard lcard--gate">'
      + cardHead("The hardware gate", chip(g.tripped ? "ok" : "empty", g.tripped ? "open" : "closed"), g.tripped ? "lit" : "faint")
      + gateBody + "</section>";

    // ---- running costs + line items
    var lines = vm.lines;
    var lineBody;
    if (unav) { lineBody = stateBlock(sp.state, sp.note, ""); }
    else if (lines && lines.length) {
      lineBody = '<div class="lrow lrow--head"><div>Date</div><div>Line item</div><div>Category</div><div class="r">Amount</div></div>'
        + lines.map(function (l) {
          var cat = VM.text(l.category);
          return '<div class="lrow"><div class="v v--dim">' + esc(VM.text(l.date)) + "</div>"
            + '<div class="item">' + esc(VM.text(l.note).slice(0, 96)) + (l.estimate ? ' <span class="est">est.</span>' : "") + "</div>"
            + '<div><span class="sbchip">' + esc(RULES.spend_category_labels[cat] || cat) + "</span></div>"
            + '<div class="r v">' + esc(isFinite(l.amount_usd) ? VM.usd(-l.amount_usd) : MISSING) + "</div></div>";
        }).join("")
        + '<div class="lrow-foot"><span>' + esc(VM.count(lines.length)) + " lines · fees " + esc(VM.usd(0))
        + " (no fills)</span><span>total " + esc(vm.lines_total_text) + "</span></div>";
    } else {
      lineBody = absent(sp.state, sp.note,
        lines === null ? "Line items are not exported yet — the ledger tables feed this list."
          : "No line yet. The first row in a ledger month table lands here.", stamp);
    }
    var runCard = '<section class="lcard lcard--run">'
      + '<div class="run-left"><span class="label">Running costs · all-time</span>'
      + '<span class="run-big ' + esc(vm.running_tone) + '">' + (vm.running_tone === "unavailable" ? GLYPH_UNAVAILABLE + " " + esc(vm.running_text) : esc(vm.running_text)) + "</span>"
      + '<p>This is the line the <a href="index.html">Atlas dial</a> subtracts. It is never netted against strategy P&amp;L. '
      + "Building costs (LLM-build) are not running costs (D-136) and stay out of this figure.</p>"
      + '<span class="stamp">' + esc(stamp) + " · feeds atlas · all-time up/down</span></div>"
      + '<div class="run-right">' + lineBody + "</div>"
      + "</section>";

    var malformed = sp.malformed.length
      ? '<section class="lcard lcard--bad">'
        + cardHead("Lines the exporter could not parse", chip("warn", VM.count(sp.malformed.length) + " malformed"), "faint")
        + '<ul class="plainlist">' + sp.malformed.map(function (m) { return "<li>" + esc(m) + "</li>"; }).join("") + "</ul>"
        + '<div class="lcard-foot">These rows exist in the ledger and are NOT in any figure above. Fix the row; every total here is a lower bound until then.</div>'
        + "</section>"
      : "";

    return titlebar({
      title: "Ledger",
      state: unav ? "unavailable" : (sp.months.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(sp.months.length) + (sp.months.length === 1 ? " month on record" : " months on record")},
        {tone: "ink", label: (subs ? VM.count(subs.length) : MISSING) + " subscriptions"},
        {tone: g.tripped ? "ok" : "ink", label: "hardware gate · " + (g.streak === null ? MISSING : VM.count(g.streak)) + " of " + VM.count(g.months_required)}],
      right: ["Every dollar the system costs, and the one line the Atlas dial reads."],
      stamp: stamp
    })
      + '<div class="ledger-grid">' + monthsCard + subsCard + gateCard + runCard + "</div>"
      + malformed;
  }

  // ---------------------------------------------------------- Research
  // Research.dc.html: three numbered sections — the slate (status path in the
  // card head, then one row per hypothesis), the tribute roster (two-up cards
  // with the mechanism verbatim and a dashed "next" slot), and the rules
  // record (locked holdout beside the amendments).

  function sectionHead(n, title, stamp) {
    return '<div class="sectionhead"><span class="sh-title">' + esc(n ? n + " · " + title : title)
      + '</span><span class="stamp">' + esc(stamp) + "</span></div>";
  }

  function pathChips(path) {
    return path.map(function (s, i) {
      return '<span class="pstep' + (s.lit ? " on" : "") + '">' + stardot(s.lit ? "lit" : "faint", "xs")
        + esc(s.label) + ' <b>' + esc(VM.count(s.count)) + "</b></span>"
        + (i < path.length - 1 ? '<i class="plink" aria-hidden="true"></i>' : "");
    }).join("");
  }

  function researchPage(vm) {
    var tr = vm.tributes;
    var reg = vm.registry;
    var regUnav = (reg.state === "unavailable" || reg.state === "unknown");
    var trUnav = (tr.state === "unavailable" || tr.state === "unknown");
    var parts = [];

    parts.push(titlebar({
      title: "Research",
      state: trUnav ? "unavailable" : (tr.cards.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(vm.counts.hypotheses) + " hypotheses"},
        {tone: "ink", label: VM.count(vm.counts.tributes) + " tributes"},
        {tone: "ink", label: VM.count(vm.counts.amendments) + " amendments"}],
      right: ["Pre-registered before any test. Read-only."],
      stamp: "holdout locked " + vm.registered_text + " · never run"
    }));

    // --- 1 · the slate
    var slateBody;
    if (regUnav) { slateBody = stateBlock(reg.state, reg.note, ""); }
    else if (vm.hypotheses.length) {
      slateBody = '<div class="hrow hrow--head"><div>Id</div><div>Hypothesis</div><div>District</div>'
        + "<div>Predicted sign</div><div>Status</div><div class=\"r\">Registered</div></div>"
        + vm.hypotheses.map(function (h) {
          return '<div class="hrow"><div class="hid">' + esc(h.id) + "</div>"
            + '<div class="htext">' + esc(h.title)
            + (h.mechanism !== MISSING ? '<span class="hmech">' + esc(h.mechanism) + "</span>" : "") + "</div>"
            + '<div><span class="sbchip">' + esc(h.district) + "</span></div>"
            + '<div class="hsign">' + esc(h.sign) + "</div>"
            + '<div class="hstat">' + stardot("lit", "xs") + "registered</div>"
            + '<div class="r hdate">' + esc(h.added_by === "original slate" ? "original slate" : h.added_by)
            + (h.registered !== MISSING && h.registered !== "" ? " · " + esc(h.registered) : "") + "</div></div>";
        }).join("");
    } else {
      slateBody = absent(reg.state, reg.note, "No hypothesis is on the slate. RULES §4 fills this table.", vm.stamp);
    }
    parts.push('<section class="sect">' + sectionHead("1", "The slate · " + VM.count(vm.counts.hypotheses)
      + " pre-registered hypotheses", vm.stamp)
      + '<div class="lcard">'
      + '<div class="pathbar">' + '<span class="label">Status path</span>' + pathChips(vm.path)
      + '<span class="grow"></span><span class="pathnote">A hypothesis moves right only by verdict.</span></div>'
      + slateBody + "</div></section>");

    // --- 2 · tribute roster
    var cards = tr.cards.map(function (c) {
      var mech = c.mechanism_present
        ? '<p class="mechanism">' + esc(c.mechanism) + "</p>"
        : '<p class="mechanism mechanism--absent">' + GLYPH_UNAVAILABLE
          + " no mechanism paragraph in the snapshot — a tribute cannot be admitted without one.</p>";
      return '<article class="lcard tcard" id="' + esc(c.id) + '">'
        + '<div class="tc-head"><div class="tc-left"><div class="tc-name">' + stardot("lit", "sm")
        + "<span>" + esc(VM.humanName(c.name)) + "</span></div>"
        + '<div class="chips">' + [c.family, c.district, c.status].map(function (x) {
          return '<span class="sbchip">' + esc(x) + "</span>";
        }).join("") + "</div></div>"
        + '<div class="tc-right"><span class="tc-id">' + esc(c.id) + '</span><span class="stamp">horizon '
        + esc(c.horizon) + "</span></div></div>"
        + '<div class="tc-body"><span class="label">Mechanism · verbatim</span>' + mech
        + '<div class="kvs">' + (c.kill_criteria.length
          ? c.kill_criteria.map(function (k) {
            return '<div class="kv"><span class="k">' + esc(k.k) + '</span><span class="v">' + esc(k.v) + "</span></div>";
          }).join("")
          : '<p class="none">' + esc(MISSING) + " no kill criteria in the snapshot</p>") + "</div></div>"
        + '<div class="tc-foot"><span>registry · registered ' + esc(c.trials_at_entry === MISSING ? MISSING : "at N = " + c.trials_at_entry)
        + "</span><span>holdout " + esc(c.holdout_period) + "</span><span>arena · awaits trial #1</span></div>"
        + "</article>";
    }).join("");
    var nextSlot = '<div class="lcard lcard--dashed nextslot">' + stardot("faint")
      + "<p>Next tribute · none registered. Lights when a hypothesis is written up as a strategy.</p></div>";
    var roster = tr.cards.length
      ? '<div class="tgrid">' + cards + nextSlot + "</div>"
      : (trUnav ? stateBlock(tr.state, tr.note, "")
        : '<div class="lcard">' + absent(tr.state, tr.note,
          "No tribute is registered. The first manifest under tributes/ lights this shelf.", vm.tstamp) + "</div>");
    parts.push('<section class="sect">'
      + sectionHead("2", "Tribute roster · " + VM.count(tr.cards.length) + (tr.cards.length === 1 ? " draft" : " drafts"),
        vm.tstamp + " · mechanism shown verbatim")
      + roster + liveButEmpty(tr.state, tr.cards.length, "tributes") + "</section>");

    // --- 3 · rules record
    var hoBody;
    if (regUnav) { hoBody = stateBlock(reg.state, reg.note, ""); }
    else if (vm.holdout.length) {
      hoBody = vm.holdout.map(function (h) {
        return '<div class="kvrow"><span class="k">' + esc(h.district) + '</span><span class="v">' + esc(h.period) + "</span></div>";
      }).join("") + '<p class="card-note">Opened once per strategy, at graduation, by a human. Any read before that '
        + "is a rules breach and is logged.</p>";
    } else {
      hoBody = absent(reg.state, reg.note, "No holdout period is declared in the rulebook snapshot.", vm.stamp);
    }
    var amBody;
    if (regUnav) { amBody = stateBlock(reg.state, reg.note, ""); }
    else if (vm.amendments.length) {
      amBody = vm.amendments.map(function (a) {
        return '<div class="amrow"><span class="aid">' + esc(a.n) + '</span><span class="adate">' + esc(a.date) + "</span>"
          + '<span class="abody"><span class="at">' + esc(a.title) + '</span><span class="ab">' + esc(a.body) + "</span></span></div>";
      }).join("");
    } else {
      amBody = absent(reg.state, reg.note, "No amendment. The original text stands unchanged.", vm.stamp);
    }
    var latest = vm.amendments.length ? vm.amendments[vm.amendments.length - 1].date : MISSING;
    parts.push('<section class="sect">' + sectionHead("3", "Rules record", vm.stamp)
      + '<div class="rulesgrid">'
      + '<div class="lcard">' + cardHead("Locked holdout", '<span class="sbchip">never run</span>',
        vm.holdout.length ? "lit" : "faint") + hoBody + "</div>"
      + '<div class="lcard">' + cardHead("Amendments",
        '<span class="lcard-num">' + esc(VM.count(vm.amendments.length)) + (latest !== MISSING ? " · latest " + esc(latest) : "") + "</span>",
        vm.amendments.length ? "lit" : "faint") + amBody + "</div>"
      + "</div></section>");
    return parts.join("");
  }

  // -------------------------------------------------------------- Data
  // Data.dc.html: the heartbeat and continuity clock beside coverage per
  // feed; the QC verdict beside the incident register; the cost-calibration
  // trail beside fill-simulation validation; then the safeguard board.

  function feedRowHtml(f) {
    // "faint", not "empty": .empty is the empty-state block's own class
    var tone = f.state === "live" ? "ok"
      : ((f.state === "late" || f.state === "stale") ? "warn"
        : ((f.state === "off" || f.state === "final") ? "faint"
          : (f.state === "silent" ? "bad" : "unavailable")));
    var word = RULES.feed_state_words[f.state] || f.state;
    return '<div class="frow"><div class="fname"><span class="s">' + esc(f.symbol) + '</span><span class="n">'
      + esc(f.venue) + " · " + esc(f.channel) + (f.expected ? " · expected" : "") + "</span></div>"
      + '<div class="v v--dim">' + esc(f.last_seen || MISSING) + "</div>"
      + '<div class="r v">' + esc(f.age_text) + "</div>"
      + '<div class="r fstate ' + tone + '"><i></i>' + esc(word) + "</div></div>";
  }

  /** One research dataset: what it is, what proves it, and the licence on it. */
  function datasetRowHtml(d) {
    var lines = [];
    if (d.what !== MISSING && d.what) { lines.push(esc(d.what)); }
    if (d.used_for !== MISSING && d.used_for) { lines.push("used for " + esc(d.used_for)); }
    return '<div class="dsrow"><div class="dsname"><span class="s">' + esc(d.label) + "</span>"
      + '<span class="n">' + (lines.length ? lines.join(" · ") : esc(d.note)) + "</span></div>"
      + '<div class="dscov"><span class="v">' + esc(d.coverage_text) + "</span>"
      + '<span class="k">' + esc(d.span_text === MISSING ? "coverage" : "listed " + d.span_text) + "</span></div>"
      + '<div class="r fstate ' + esc(d.tone) + '"><i></i>'
      + (d.tone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(d.word) + "</div>"
      + '<div class="dsfoot"><span class="dslic">' + esc(d.access) + "</span>"
      + (d.holdout_text === MISSING ? "" : '<span class="dshold">holdout ' + esc(d.holdout_text)
        + esc(d.holdout_refused ? " · refused at the source" : "") + "</span>")
      + (d.evidence === MISSING ? "" : '<span class="dsev">proved by ' + esc(d.evidence) + "</span>")
      + (d.status_note ? '<span class="dswhy">' + esc(d.status_note) + "</span>" : "")
      + "</div></div>";
  }

  /** One asset class: a collapsed bar with its health, opening on the feeds it records (D-149). */
  function assetClassHtml(c, vm) {
    var research = c.kind === "research" ? c.datasets : null;
    var chips, body;
    if (research) {
      // datasets, not feeds — counting feeds here would print "0 feeds" over a
      // class that is working exactly as designed (D-154)
      chips = ['<span class="sbchip">' + esc(VM.count(research.count))
        + (research.count === 1 ? " dataset" : " datasets") + "</span>"];
      [["ready", "ok"], ["licensed", "research"], ["unavailable", "unavailable"]].forEach(function (k) {
        if (research.counts[k[0]]) {
          chips.push('<span class="sbchip ' + esc(k[1]) + '">' + esc(VM.count(research.counts[k[0]]))
            + " " + esc(RULES.dataset_state_words[k[0]]) + "</span>");
        }
      });
      if (!research.readable) {
        body = stateBlock(research.state, research.note, "");
      } else if (!research.count) {
        body = '<div class="empty empty--row">' + stardot("faint", "sm")
          + "<p>No research dataset is licensed yet. Lights " + esc(c.lights) + ".</p></div>";
      } else {
        body = '<p class="dsintro">' + esc(research.sentence) + ".</p>"
          + '<div class="dsrow dsrow--head"><div>Dataset</div><div>Coverage</div><div class="r">State</div></div>'
          + research.rows.map(datasetRowHtml).join("");
      }
      return assetClassShellHtml(c, vm, chips, body,
        esc(c.district ? c.district + " · " : "") + esc(research.sentence) + " · " + esc(research.stamp));
    }
    chips = ['<span class="sbchip">' + esc(VM.count(c.count)) + (c.count === 1 ? " feed" : " feeds") + "</span>"];
    [["live", "ok", "recording"], ["late", "warn", "late"], ["stale", "warn", "stale"], ["silent", "bad", "silent"],
      ["never", "bad", "never"], ["final", "empty", "settled"], ["off", "empty", "off"]].forEach(function (k) {
      if (c.counts[k[0]]) { chips.push('<span class="sbchip ' + (k[1] === "empty" ? "faint" : k[1]) + '">' + esc(VM.count(c.counts[k[0]])) + " " + k[2] + "</span>"); }
    });
    if (!vm.readable) {
      body = stateBlock(vm.recorder.readable ? vm.corn.state : vm.recorder.state,
        vm.recorder.readable ? vm.corn.note : vm.recorder.note, "");
    } else if (!c.count) {
      body = '<div class="empty empty--row">' + stardot("faint", "sm") + "<p>Nothing recorded for this class. Lights "
        + esc(c.lights) + ".</p></div>";
    } else {
      body = '<div class="frow frow--head"><div>Feed</div><div>Last bar</div><div class="r">Age</div><div class="r">State</div></div>'
        + c.groups.map(function (g) {
          return (g.label ? '<div class="frow--group">' + esc(g.label) + ' <span class="gcount">' + esc(VM.count(g.count))
            + (g.count === 1 ? " market" : " markets") + "</span></div>" : "")
            + g.feeds.map(feedRowHtml).join("");
        }).join("");
    }
    return assetClassShellHtml(c, vm, chips, body,
      esc(c.district ? c.district + " · " : "") + (c.count
        ? "a feed turned off deliberately reads “off”, never an outage · " + esc(vm.rstamp)
        : "lights " + esc(c.lights)));
  }

  /** The collapsed bar every asset class shares; ``foot`` is already escaped. */
  function assetClassShellHtml(c, vm, chips, body, foot) {
    return '<div class="lcard acard acard--' + esc(c.tone) + '" data-class="' + esc(c.id) + '">'
      + '<button class="row-expand" type="button" aria-expanded="false" aria-controls="ac-' + esc(c.id) + '">'
      + '<div class="ac-head">'
      + '<span class="ac-left">' + stardot(c.tone === "ok" ? "lit" : (c.tone === "bad" || c.tone === "unavailable" ? c.tone : "faint"), "sm")
      + '<span class="ac-title">' + esc(c.label) + "</span>"
      // a calm marker, not an alarm and not a health word: it says what the
      // data is FOR, and it is there in every data world (D-154)
      + (c.tag ? '<span class="actag" title="' + esc(c.tag_meaning) + '">' + esc(c.tag) + "</span>" : "")
      + '<span class="ac-sub">' + esc(c.sub) + "</span></span>"
      + '<span class="ac-counts">' + chips.join("") + "</span>"
      + '<span class="ac-newest v" title="newest bar">' + esc(c.newest_text) + "</span>"
      + '<span class="ac-health fstate ' + esc(c.tone === "empty" ? "faint" : c.tone) + '"><i></i>' + (c.tone === "unavailable" ? GLYPH_UNAVAILABLE + " " : "") + esc(c.health) + "</span>"
      + '<span class="chev" aria-hidden="true">▾</span>'
      + "</div></button>"
      + '<div class="ac-body" id="ac-' + esc(c.id) + '" hidden>' + body
      + '<div class="lcard-foot">' + foot + "</div></div></div>";
  }

  function dataPageHtml(vm) {
    var corn = vm.corn;
    var cUnav = (corn.state === "unavailable" || corn.state === "unknown");
    var v = vm.latest;
    var parts = [];
    var live = vm.live;
    var verdictChip = v.verdict === "pass" ? {tone: "ok", label: "QC pass"}
      : (v.verdict === "fail" ? {tone: "bad", label: "QC fail"} : {tone: "empty", label: "no QC report"});

    parts.push(titlebar({
      title: "Data",
      state: !vm.readable ? "unavailable" : (live ? "lit" : "faint"),
      chips: [{tone: "ink", label: VM.count(vm.feeds.length) + (vm.feeds.length === 1 ? " feed" : " feeds")},
        {tone: live ? "ok" : "ink", label: VM.count(live) + " recording"},
        {tone: vm.incidents.count ? "warn" : "ink",
          label: VM.count(vm.incidents.count) + (vm.incidents.count === 1 ? " incident" : " incidents")},
        verdictChip],
      right: ["Recorder, QC, costs and calibration. Read-only."],
      stamp: vm.rstamp
    }));

    // --- 0 · what needs a human, before anything that needs interpreting
    parts.push(alertBoard(vm.alerts));

    // --- 1 · heartbeat + clock beside the feeds, one bar per asset class
    var beats = vm.beats.map(function (b) {
      return '<i class="' + (b.ok ? "ok" : "miss") + '" style="height:' + (b.ok ? 22 : 9) + 'px" title="'
        + esc(b.date + (b.ok ? " · pass" : " · fail · gaps " + b.gaps)) + '"></i>';
    }).join("");
    var beatWord = !vm.readable ? "unknown" : (live ? "live" : "no feed");
    var beatCard = '<div class="lcard pad">'
      + '<div class="pad-head">' + stardot(live ? "ok" : (!vm.readable ? "unavailable" : "faint"), "sm")
      + '<span class="label">Recorder heartbeat</span><span class="grow"></span>'
      + '<span class="mono ' + (live ? "ok" : "empty") + '">' + esc(beatWord) + "</span></div>"
      + '<div class="big-row"><span class="bignum">' + esc(vm.newest_iso ? vm.newest_iso.replace("T", " ").replace("Z", "") : MISSING)
      + '</span><span class="bn">UTC · newest bar seen · ' + esc(vm.newest_text) + "</span></div>"
      + (vm.beats.length
        ? '<div class="heartbeat" aria-label="last ' + vm.beats.length + ' nightly QC reports">' + beats + "</div>"
        : '<div class="heartbeat heartbeat--empty" aria-hidden="true"></div>')
      + '<div class="pad-foot"><span>' + esc(VM.count(vm.beats.length)) + " nightly QC reports shown · "
      + esc(VM.count(vm.missed)) + " failed</span><span>" + esc(vm.feed_source === "recorder"
        ? "store read " + (vm.recorder.as_of || MISSING) : "from the nightly audit — the store could not be read here") + "</span></div></div>";
    var ck = vm.clock;
    var frac = ck.elapsed === null ? null : Math.max(0, Math.min(1, ck.elapsed / ck.target));
    var clockCard = '<div class="lcard pad">'
      + '<span class="label">Continuity clock · 72 h acceptance</span>'
      + '<div class="big-row"><span class="bignum' + (ck.elapsed === null ? " empty" : "") + '">' + esc(ck.elapsed_text)
      + '</span><span class="bn">of 72h unbroken</span></div>'
      + '<div class="meter' + (frac === null ? " meter--empty" : "") + '">'
      + (frac === null ? "" : '<i style="width:' + (Math.round(frac * 1000) / 10) + '%"></i>') + "</div>"
      + '<div class="pad-grid"><div><span class="v">' + esc(ck.started) + '</span><span class="k">started</span></div>'
      + '<div><span class="v">' + esc(ck.completes) + '</span><span class="k">completes</span></div></div>'
      + '<div class="pad-foot"><span>' + (ck.accepted ? "accepted" : "not yet accepted")
      + "</span><span>meta · " + esc(RULES.glossary["72h clock"].slice(0, 48)) + "…</span></div></div>";

    var classes = '<div class="classes">'
      + (vm.readable ? "" : '<div class="lcard">' + stateBlock(vm.recorder.readable ? corn.state : vm.recorder.state,
        vm.recorder.readable ? corn.note : vm.recorder.note, "") + "</div>")
      + vm.classes.map(function (c) { return assetClassHtml(c, vm); }).join("")
      + '<div class="classes-foot">one bar per asset class · open a bar for every feed it records · '
      + esc(vm.feed_source === "recorder" ? "states are the store's own, aged against the QC tolerances" : "states read from the last nightly audit") + "</div></div>";
    parts.push('<div class="dgrid">' + '<div class="dcol">' + beatCard + clockCard + "</div>" + classes + "</div>");

    // --- 2 · QC verdict + incidents
    var qcCard = '<div class="lcard pad">'
      + '<div class="qcv"><span class="qdot ' + esc(v.verdict) + '"></span><span class="qword ' + esc(v.verdict) + '">'
      + esc(v.verdict === "pass" ? "PASS" : (v.verdict === "fail" ? "FAIL" : GLYPH_UNAVAILABLE + " NO REPORT")) + "</span></div>"
      + (v.verdict === "unknown"
        ? '<p class="qtext">' + esc(cUnav ? corn.note : "No nightly QC report has been written yet. The first one lands after a full night of recording.") + "</p>"
        : '<p class="qtext">Report ' + esc(v.date) + " · " + esc(v.gaps) + " gaps · "
          + esc(v.missing.length ? v.missing.join(", ") + " missing" : "no missing feed") + ".</p>"
          + (v.notes.length ? '<p class="qnote">' + esc(v.notes.join(" · ")) + "</p>" : ""))
      + '<span class="stamp">' + esc(vm.stamp) + "</span></div>";
    var incRows = vm.incidents.rows.length
      ? vm.incidents.rows.map(function (r, i) {
        return '<div class="incrow"><button class="row-expand" type="button" aria-expanded="false" aria-controls="inc-' + i + '">'
          + '<div class="inc-head"><span class="ichip ' + esc(r.severity) + '">' + esc(r.severity === "bad" ? "OUTAGE" : "WARNING") + "</span>"
          + '<span class="iwhat">' + esc(r.title) + '</span><span class="istate">open <span class="chev">▾</span></span></div></button>'
          + '<div class="inc-body" id="inc-' + i + '" hidden><div class="ib"><span class="label">What happened</span><p>' + esc(r.detail) + "</p></div>"
          + '<div class="ib"><span class="label">Fix</span><p>' + esc(r.fix) + "</p></div></div></div>";
      }).join("")
      : '<div class="empty empty--row">' + stardot("ok", "sm")
        + "<p>No open incident. Checks run: QC verdict on the tape, source readability, snapshot age ("
        + esc(vm.incidents.fresh.age_text) + "). A clear board means these checks passed — not that nothing can be wrong.</p></div>";
    parts.push('<section class="sect">' + sectionHead("", "QC verdict · incidents", vm.stamp)
      + '<div class="qgrid">' + qcCard + '<div class="lcard">' + incRows
      + '<div class="lcard-foot">Open a row for its fix. Rows appear only for what the snapshots can prove.</div></div></div></section>');

    // --- 3 · costs & calibration
    parts.push('<section class="sect">' + sectionHead("", "Costs &amp; calibration",
      "cost model · fill-sim · " + vm.stamp)
      + '<div class="cgrid">' + calibrationCard(vm.calibration) + fillsimCard(vm.fillsim) + "</div></section>");

    // --- 4 · safeguards
    parts.push('<section class="sect">' + sectionHead("", "Safeguards &amp; red team",
      "suites + findings register") + safeguardsCard(vm.safeguards) + "</section>");
    return parts.join("");
  }

  function calibrationCard(vm) {
    var unav = (vm.state === "unavailable" || vm.state === "unknown");
    var body;
    if (unav) { body = stateBlock(vm.state, vm.note, ""); }
    else if (vm.symbols.length) {
      body = vm.symbols.map(function (s) {
        return '<div class="calsym"><span class="sym">' + esc(s.symbol) + "</span></div>"
          + s.fields.map(function (f) {
            return '<div class="calrow"><div class="cf">' + esc(f.field) + "</div>"
              + '<div class="v r">' + esc(f.guess) + '</div><div class="v r">' + esc(f.measured) + "</div>"
              + '<div class="v r">' + esc(f.applied) + "</div>"
              + '<div><span class="sbchip ' + esc(f.chip.tone) + '">' + esc(f.chip.label) + "</span>"
              + '<span class="plain">' + esc(f.chip.plain) + "</span></div>"
              + '<div class="why">' + esc(f.reason) + "</div></div>";
          }).join("");
      }).join("");
      body = '<div class="calrow calrow--head"><div>Cost field</div><div class="r">Guess</div><div class="r">Measured</div>'
        + '<div class="r">Applied</div><div>Decision · why</div></div>' + body;
    } else {
      body = absent(vm.state, vm.note, "No cost parameter has been measured yet.", "costs");
    }
    return '<div class="lcard">'
      + cardHead("Cost-calibration decision trail",
        '<span class="lcard-num">' + esc(VM.count(vm.symbols.length)) + " symbols</span>", vm.symbols.length ? "lit" : "faint")
      + '<p class="card-note">A cost may always be made harsher; making it gentler than the pre-registered guess takes a '
      + "written, dated amendment. That is why some measurements sit here measured but unused.</p>"
      + body + "</div>";
  }

  function fillsimCard(vm) {
    var unav = (vm.state === "unavailable" || vm.state === "unknown");
    var body;
    if (unav) { body = stateBlock(vm.state, vm.note, ""); }
    else if (vm.symbols.length) {
      body = '<div class="fsrow fsrow--head"><div>Feed</div><div>Clean sample</div><div class="r">Optimism</div><div class="r">Verdict</div></div>'
        + vm.symbols.map(function (s) {
          var pct = s.clean_fraction === null ? null : Math.round(s.clean_fraction * 1000) / 10;
          return '<div class="fsrow"><div class="fsym">' + esc(s.symbol) + "</div>"
            + '<div class="fsbar"><span class="bar">' + (pct === null ? "" : '<i style="width:' + pct + '%"></i>')
            + '</span><span class="n">' + esc(s.clean) + " of " + esc(s.sweeps) + " (" + esc(s.clean_pct) + ")</span></div>"
            + '<div class="r v">' + esc(s.median_optimism_bps) + " bps</div>"
            + '<div class="r"><span class="sbchip ' + esc(s.verdict_tone) + '">' + esc(s.verdict) + "</span></div></div>";
        }).join("")
        + '<div class="card-note"><b>Root cause.</b> ' + esc(vm.root_cause) + "</div>"
        + '<div class="lcard-foot">' + esc(vm.report_path) + "</div>";
    } else {
      body = absent(vm.state, vm.note, "The fill-simulator validation study has not been run yet.", "fill-sim");
    }
    return '<div class="lcard">'
      + cardHead("Fill-simulation validation", '<span class="sbchip">vs recorded trades</span>', vm.symbols.length ? "lit" : "faint")
      + '<p class="card-note">' + esc(RULES.glossary["optimism (bps)"]) + "</p>" + body + "</div>";
  }

  function safeguardsCard(vm) {
    var unav = (vm.state === "unavailable" || vm.state === "unknown");
    if (unav) { return '<div class="lcard">' + stateBlock(vm.state, vm.note, "") + "</div>"; }
    var suites = vm.suites.map(function (s) {
      return '<div class="sgrow"><div class="n"><span>' + esc(s.name) + '</span><span class="src">' + esc(s.source)
        + '</span></div><div><span class="sbchip ' + esc(s.chip.tone) + '">' + esc(s.chip.label) + "</span></div></div>";
    }).join("");
    var findings = vm.findings.map(function (f) {
      return '<div class="sgrow sgrow--f"><div class="fid">' + esc(f.id) + "</div>"
        + '<div class="n">' + esc(f.title) + "</div>"
        + '<div><span class="sbchip ' + esc(f.chip.tone) + '">' + esc(f.chip.label) + "</span></div>"
        + '<div class="src">' + esc(f.where) + "</div>"
        + '<div class="src">' + esc(f.closed_by) + "</div></div>";
    }).join("");
    return '<div class="sggrid">'
      + '<div class="lcard">' + cardHead("Suites", '<span class="lcard-num">' + esc(VM.count(vm.suites.length)) + "</span>",
        vm.suites.length ? "lit" : "faint")
      + (vm.suites.length ? suites : absent(vm.state, vm.note, "No suite result recorded yet.", "safeguards")) + "</div>"
      + '<div class="lcard">' + cardHead("Red-team findings register",
        '<span class="lcard-num">' + esc(VM.count(vm.findings.length)) + "</span>", vm.findings.length ? "lit" : "faint")
      + (vm.findings.length ? findings : absent(vm.state, vm.note, "No red-team finding recorded yet.", "safeguards"))
      + '<div class="lcard-foot">an un-run suite reads UNKNOWN — could-not-read, never green</div></div>'
      + "</div>";
  }

  // ----------------------------------------------------------- Testing
  // Testing.dc.html: the N hero beside the eight-gate rail, then one card per
  // strategy — name and chips beside its eight gate chips, five statistics,
  // and the standing-bar line (D-137's "N at judgment · bar then · bar today"),
  // now wired to the nightly RULES §2 re-check (dsr.json, D-137 C22).

  /**
   * The honest state of the standing re-check itself, ABOVE any per-card
   * detail: `dsr.json` never having run, or having run and found nothing
   * currently judged/ALIVE, are both the same "empty" fact from the site's
   * point of view (CONTRACT rule 3) and get the same one sentence — the
   * exporter's own note is free to say which, but the page never invents a
   * distinction the snapshot's `status` does not carry. `unavailable` gets
   * the loud could-not-read block instead, same as every other panel here.
   */
  function dsrRunNote(dsrVm) {
    var lede = '<p class="lede">' + term("standing DSR re-check") + "</p>";
    if (!dsrVm.rows.length) {
      return lede + '<div class="lcard">' + absent(dsrVm.state, dsrVm.note,
        "No judged tribute yet — the nightly re-check has nothing to re-score.", dsrVm.stamp) + "</div>";
    }
    return lede + '<p class="footnote">' + esc(dsrVm.stamp) + "</p>";
  }

  /**
   * One judged tribute's standing-bar line. `dsrRow` is this tribute's own
   * row from `dsr.json` (undefined when the re-check has never covered this
   * tribute yet — not run is not the same as "not judged", so it gets its
   * own honest phrase rather than either MISSING dashes or a fabricated
   * "clears"). The unreadable/decayed/error reason (`detail`) is rendered
   * whenever the row carries one, regardless of status, so it is never
   * hidden behind a chip.
   */
  function dsrBarBits(r, dsrRow) {
    if (!r.judged) {
      return '<span>bar then <b>' + esc(MISSING) + "</b></span><i>·</i>"
        + '<span>bar today <b>' + esc(MISSING) + "</b></span><i>·</i>"
        + '<span>still clears <b>not judged</b></span>';
    }
    if (!dsrRow) {
      return '<span>N at judgment <b>' + esc(r.n_at_judgment) + "</b></span><i>·</i>"
        + '<span>bar then <b>' + esc(r.dsr) + "</b></span><i>·</i>"
        + '<span>bar today <b>' + esc(MISSING) + "</b></span><i>·</i>"
        + '<span>still clears <b>not yet re-checked</b></span>';
    }
    return '<span>N <b>' + esc(dsrRow.n_at_judgment) + "</b> → <b>" + esc(dsrRow.n_today) + "</b></span><i>·</i>"
      + '<span>bar then <b>' + esc(dsrRow.dsr_at_judgment) + "</b></span><i>·</i>"
      + '<span>bar today <b>' + esc(dsrRow.dsr_today) + "</b></span><i>·</i>"
      + "<span>" + chip(dsrRow.chip.tone, dsrRow.chip.label)
      + (dsrRow.frozen ? ' <span class="sbchip warn">frozen → cryo</span>' : "") + "</span>"
      + (dsrRow.detail !== MISSING
        ? '<i>·</i><span class="bn" title="' + esc(dsrRow.chip.plain) + '">' + esc(dsrRow.detail) + "</span>"
        : "");
  }

  function gateChipRow(gates) {
    return '<div class="gchips">' + gates.map(function (g) {
      return '<div class="gchip"><span class="nm" title="' + esc(g.plain) + '">' + esc(g.n) + " · " + esc(g.name) + "</span>"
        + '<span class="val ' + esc(g.tone) + '">' + esc(g.label) + "</span></div>";
    }).join("") + "</div>";
  }

  function statCell(label, value, note, live) {
    return '<div class="stat"><span class="k">' + esc(label) + '</span><span class="v' + (live ? " live" : "") + '">'
      + esc(value) + '</span><span class="n">' + esc(note) + "</span></div>";
  }

  function strategyCard(r, gates, dsrByTribute, dsrStamp) {
    var judged = r.judged;
    var dsrRow = judged && dsrByTribute ? dsrByTribute[r.id] : null;
    return '<article class="lcard scard" data-district="' + esc(r.district) + '">'
      + '<div class="sc-head"><div class="sc-left"><span class="sc-name">' + esc(r.name) + "</span>"
      + '<div class="chips">' + [r.family, r.district, r.status].map(function (x) {
        return '<span class="sbchip">' + esc(x) + "</span>";
      }).join("") + "</div>"
      + '<div class="sc-state">' + stardot(judged ? "lit" : "faint", "sm")
      + "<span>" + esc(judged ? "Judged · " + r.id + " · " + r.outcome : "Awaits trial #1 (" + r.id + ").") + "</span></div></div>"
      + gateChipRow(r.gates) + "</div>"
      + '<div class="sc-stats">'
      + statCell("Raw Sharpe", r.raw_sharpe, judged ? "arena · at judgment" : "arena · awaits trial #1", judged)
      + statCell("Deflated Sharpe · at N = " + (r.n_at_judgment === MISSING ? "—" : r.n_at_judgment), r.dsr,
        judged ? "arena · at judgment" : "arena · awaits trial #1", judged)
      + statCell("N at judgment", r.n_at_judgment, judged ? "trial counter" : "sweep · not started", judged)
      + statCell("Holdout", r.holdout, "until graduation", judged)
      + statCell("Outcome", r.outcome, judged ? "gauntlet verdict" : "gauntlet · not run", judged)
      + "</div>"
      + '<div class="barline"><span class="label">' + esc(judged ? "Judged" : "Alive") + "</span>"
      + dsrBarBits(r, dsrRow)
      + '<span class="grow"></span><span class="bn">'
      + ((judged && dsrRow) ? "RULES §2 re-check · " + esc(dsrStamp) : "the bar is recomputed each time N grows (D-137)")
      + "</span></div>"
      + (r.blockers.length ? '<p class="card-note">Graduation blockers: ' + esc(r.blockers.join("; ")) + "</p>" : "")
      + "</article>";
  }

  function testingPage(vm) {
    var tr = vm.tributes, vd = vm.verdicts, trl = vm.trials;
    var nUnav = !(trl.state === "live" || trl.state === "empty");
    var parts = [];
    parts.push(titlebar({
      title: "Testing",
      state: nUnav ? "unavailable" : (vd.list.length ? "lit" : "faint"),
      chips: [{tone: "ink", label: "The Arena"}, {tone: "ink", label: "The Gauntlet"},
        {tone: vd.list.length ? "ink" : "empty", label: VM.count(vd.list.length) + " judged"}],
      right: ["Verdicts only. Synthetic runs are never shown as results."],
      stamp: "next trial · " + vm.next_trial + " · awaits"
    }));

    var tallies = vm.tallies.map(function (t) {
      return '<div class="tally"><span class="v' + (t.live ? " live" : "") + '">' + esc(t.value)
        + '</span><span class="k">' + esc(t.label) + "</span></div>";
    }).join("");
    var nHero = '<div class="lcard nhero">'
      + '<span class="label">Global trial counter</span>'
      + '<div class="n-row"><span class="n-eq">N =</span>'
      + '<span class="n-big' + (nUnav ? " unavailable" : (vm.n > 0 ? " live" : "")) + '">'
      + (nUnav ? GLYPH_UNAVAILABLE + " " : "") + esc(vm.n_text) + "</span>"
      + '<span class="n-note"><span>trials judged, all strategies, all time</span>'
      + '<span class="stamp">' + esc(vm.n_stamp) + " · counter of record " + esc(vm.counter_of_record) + "</span></span></div>"
      + (nUnav ? stateBlock(trl.state, trl.note, "")
        : '<div class="n-plain"><p class="lead">Awaits trial #1 (' + esc(vm.next_trial) + ").</p>"
          + '<p>Every deflated Sharpe is computed against N. The bar rises for everyone as N grows; '
          + "an early pass is not permanent.</p></div>")
      + '<div class="tallies">' + tallies + "</div></div>";

    var rail = '<div class="lcard grail">'
      + '<div class="grail-head"><span class="label">The eight gates, in order</span><span class="stamp">gauntlet · RULES §5</span></div>'
      + '<div class="gates">' + vm.gates.map(function (g) {
        return '<div class="gate">' + stardot("faint", "sm") + '<span class="num">' + esc(g.n) + "</span>"
          + '<span class="nm">' + esc(g.name) + '</span><span class="what">' + esc(g.what) + "</span></div>";
      }).join("") + "</div>"
      + '<div class="gates-list">' + vm.gates.map(function (g) {
        return '<div class="grow-row"><span class="num">' + esc(g.n) + "</span>" + stardot("faint", "sm")
          + '<span class="nm">' + esc(g.name) + '</span><span class="what">' + esc(g.what) + "</span></div>";
      }).join("") + "</div>"
      + '<div class="vkey"><span class="label">Verdict chips</span>'
      + '<span class="vc pass">PASS</span><span class="vc fail">FAIL</span><span class="vc cond">COND</span>'
      + '<span class="vc none">not judged</span><span class="grow"></span>'
      + '<span class="bn">Holdout stays “not run” until graduation.</span></div></div>';
    parts.push('<div class="thero">' + nHero + rail + "</div>");

    var dsrByTribute = {};
    vm.dsr.rows.forEach(function (row) { dsrByTribute[row.tribute_id] = row; });
    var rows = vm.judged.concat(vm.pending);
    var body = rows.length
      ? rows.map(function (r) { return strategyCard(r, vm.gates, dsrByTribute, vm.dsr.stamp); }).join("")
      : '<div class="lcard">' + absent(tr.state, tr.note,
        "No tribute is on the bench. The first registered tribute enters the Arena as trial #1.", vm.stamp) + "</div>";
    parts.push('<section class="sect">'
      + sectionHead("", "Strategies before the Gauntlet", vm.stamp + " · " + VM.count(tr.cards.length)
        + " alive, " + VM.count(vm.judged.length) + " judged")
      + '<div class="scards">' + body + "</div>"
      + liveButEmpty(vd.state, vd.list.length, "verdicts") + "</section>");

    parts.push('<section class="sect">'
      + sectionHead("", "The standing DSR re-check", "RULES §2 · D-137 C22")
      + dsrRunNote(vm.dsr) + "</section>");
    return parts.join("");
  }

  // --------------------------------------------------------- Graveyard
  // Graveyard.dc.html: the tab pair drives the title; the kill wall is a
  // dashed lattice with the specimen plaque; the Cryochamber pairs the
  // frozen berths with the Warden.

  function graveyardPage(vm) {
    var vd = vm.verdicts;
    var unav = (vd.state === "unavailable" || vd.state === "unknown");
    var parts = [];
    parts.push('<div class="titlebar titlebar--tabs">'
      + '<div class="title-left"><div class="title-row">' + stardot(vm.stones.length ? "lit" : "faint")
      + '<h1 class="page-title" id="tab-title">Graveyard</h1></div>'
      + '<p class="title-sub" id="tab-sub">One plaque per death, with the cause written before it happened.</p></div>'
      + '<div class="tabs" role="tablist" aria-label="Graveyard or Cryochamber">'
      + '<button class="tab" role="tab" type="button" aria-selected="true" aria-controls="graveyard-panel" data-tab="graveyard">'
      + 'Graveyard <span class="count">' + esc(VM.count(vm.counts.grave)) + "</span></button>"
      + '<button class="tab" role="tab" type="button" aria-selected="false" aria-controls="cryochamber" data-tab="cryochamber">'
      + 'Cryochamber <span class="count">' + esc(VM.count(vm.counts.cryo)) + "</span></button>"
      + "</div></div>");

    // --- graveyard panel
    var filters = vm.causes.map(function (c, i) {
      return '<button class="filter" type="button" aria-pressed="' + (i === 0 ? "true" : "false")
        + '" data-key="' + (i === 0 ? "all" : "cause") + '" data-val="' + esc(i === 0 ? "" : c.label) + '">'
        + esc(c.label) + ' <span class="count">' + esc(c.count) + "</span></button>";
    }).join("");
    var slots = "";
    for (var i = 0; i < 15; i++) { slots += "<i></i>"; }
    var specimen = '<aside class="specimen" aria-label="What a stone records">'
      + '<div class="sp-head"><span class="label">What a stone records</span><span class="stamp">specimen · not a death</span></div>'
      + '<div class="stone"><div class="top"><span>Strategy name</span><span class="stamp">date of death</span></div>'
      + '<div class="chips"><span class="sbchip dashed">cause</span><span class="sbchip dashed">family</span>'
      + '<span class="sbchip dashed">district</span></div>'
      + '<div class="foot"><span>N at death <b>' + esc(MISSING) + '</b></span><span class="memo">memo</span></div></div></aside>';
    var wall;
    if (unav) {
      wall = '<div class="lcard">' + stateBlock(vd.state, vd.note, "") + "</div>";
    } else if (vm.stones.length) {
      wall = '<div class="stones" id="stones">' + vm.stones.map(function (s) {
        return '<article class="stone real" data-cause="' + esc(s.cause) + '">'
          + '<div class="top"><span class="name">' + esc(s.name) + '</span><span class="stamp">' + esc(s.id) + "</span></div>"
          + '<div class="chips"><span class="sbchip bad">' + esc(s.cause) + '</span><span class="sbchip">' + esc(s.family)
          + '</span><span class="sbchip">' + esc(s.district) + "</span></div>"
          + '<p class="memo">' + esc(s.memo) + "</p>"
          + '<div class="foot"><span>N at death <b>' + esc(s.n) + "</b></span></div></article>";
      }).join("") + "</div>";
    } else {
      wall = '<div class="wall"><div class="wall-slots" aria-hidden="true">' + slots + "</div>"
        + '<div class="wall-empty">' + stardot("faint")
        + "<p>" + esc("No deaths yet — " + RULES.empty_frames.graveyard.milestone) + "</p>"
        + '<span class="stamp">' + esc(vm.stamp) + "</span></div>" + specimen + "</div>";
    }
    parts.push('<section class="tabpanel" id="graveyard-panel" role="tabpanel" data-tab="graveyard">'
      + '<div class="causebar"><span class="label">Cause of death</span>'
      + '<div class="filters" data-list="stones">' + filters + "</div>"
      + '<span class="grow"></span><span class="stamp">' + esc(vm.stamp) + " · " + esc(VM.count(vm.counts.grave))
      + (vm.counts.grave === 1 ? " stone" : " stones") + "</span></div>"
      + wall + liveButEmpty(vd.state, vd.list.length, "verdicts") + "</section>");

    // --- cryochamber panel
    var berths = vm.berths.map(function (b) {
      return '<div class="berth real"><div class="b-left"><div class="b-name">' + stardot("warn", "sm")
        + "<span>" + esc(b.name) + '</span><span class="stamp">' + esc(b.id) + "</span></div>"
        + '<div class="chips"><span class="sbchip">' + esc(b.family) + '</span><span class="sbchip">' + esc(b.district)
        + '</span><span class="sbchip warn">frozen</span></div></div>'
        + '<div class="b-mid"><span class="label">Revival predicate · machine-checkable</span><p>' + esc(b.memo) + "</p></div>"
        + '<div class="b-right"><span class="label">Distance to revival</span><div class="usage"></div>'
        + '<div class="b-nums"><span>current ' + esc(MISSING) + "</span><span>threshold " + esc(MISSING) + "</span></div></div></div>";
    }).join("");
    var reserved = vm.reserved
      ? '<div class="berth"><div class="b-left"><div class="b-name">' + stardot("faint", "sm")
        + '<span>Reserved berth · <a href="research.html">' + esc(vm.reserved.id) + "</a></span></div>"
        + '<p class="b-note">' + esc(vm.reserved.title) + "</p>"
        + '<div class="chips"><span class="sbchip dashed">' + esc(vm.reserved.district)
        + '</span><span class="sbchip dashed">pre-registered</span></div></div>'
        + '<div class="b-mid"><span class="label">Revival predicate · machine-checkable</span>'
        + '<p class="mono">set at freeze · awaits ' + esc(vm.reserved.id) + " verdict</p>"
        + '<p class="b-note">The Warden re-evaluates every predicate on each check and revives only when every clause is true.</p></div>'
        + '<div class="b-right"><span class="label">Distance to revival</span><div class="usage"></div>'
        + '<div class="b-nums"><span>current ' + esc(MISSING) + "</span><span>threshold " + esc(MISSING) + "</span></div></div></div>"
      : "";
    var frozen = unav ? stateBlock(vd.state, vd.note, "")
      : (vm.berths.length ? berths
        : '<div class="wall wall--cryo"><div class="wall-empty">' + stardot("faint")
          + "<p>" + esc("Nothing frozen. " + RULES.empty_frames.cryochamber.milestone) + "</p>"
          + '<span class="stamp">' + esc(vm.cstamp) + "</span></div></div>");
    var warden = '<div class="lcard">' + cardHead("The Warden", '<span class="mono empty">no predicate</span>', "faint")
      + '<div class="kvrow"><span class="k">Last check</span><span class="v">' + esc(MISSING) + "</span></div>"
      + '<div class="kvrow"><span class="k">Predicates evaluated</span><span class="v">'
      + esc(VM.count(vm.berths.length)) + (vm.berths.length ? "" : " · nothing frozen") + "</span></div>"
      + '<div class="kvrow"><span class="k">Next check</span><span class="v">' + esc(MISSING) + "</span></div>"
      + '<p class="card-note">The Warden is built at Phase 6. Until then no predicate is evaluated and nothing can be '
      + "revived — a frozen strategy stays frozen.</p></div>";
    parts.push('<section class="tabpanel" id="cryochamber" role="tabpanel" data-tab="cryochamber" hidden>'
      + '<div class="cryogrid"><div class="cryo-main">'
      + sectionHead("", "Frozen strategies · revival predicates", vm.cstamp + " · " + VM.count(vm.counts.cryo) + " frozen")
      + frozen + reserved + "</div>" + warden + "</div></section>");
    return parts.join("");
  }

  // ----------------------------------------------------------- Trading
  // Trading.dc.html: positions per book, attribution predicted-vs-realized,
  // all-time transactions behind their filters, and risk limits and states.

  function tradingPage(vm) {
    var tr = vm.tributes;
    var parts = [];
    parts.push(titlebar({
      title: "Trading", state: "faint",
      chips: [{tone: "ink", label: "Victors’ Village"}, {tone: "ink", label: "The Bench"},
        {tone: "empty", label: "0 pods live"}],
      right: ["Read-only. Nothing here changes the system."],
      stamp: "phase 4 acceptance · pending"
    }));

    var books = vm.books.map(function (b) {
      return '<div class="lcard">'
        + '<div class="lcard-head">' + stardot("faint", "sm") + '<span class="lcard-title">' + esc(b.title) + "</span>"
        + '<span class="sbchip">' + esc(b.chip) + '</span><span class="grow"></span>'
        + '<span class="lcard-num">0 positions · ' + esc(b.pnl) + "</span></div>"
        + '<div class="prow prow--head"><div>Strategy</div><div>Instrument</div><div>Side</div><div class="r">Size</div>'
        + '<div class="r">Entry</div><div class="r">Mark</div><div class="r">Unrealized</div></div>'
        + '<div class="empty">' + stardot("faint") + "<p>" + esc(vm.sentence) + "</p>"
        + '<span class="stamp">' + esc(b.stamp) + "</span></div></div>";
    }).join("");
    parts.push('<section class="sect">' + sectionHead("1", "Positions per strategy",
      "broker + shadow book · " + vm.stamp) + '<div class="grid2">' + books + "</div></section>");

    var attr = vm.attribution.map(function (a) {
      return '<div class="arow' + (a.total ? " arow--total" : "") + '"><div class="al">' + esc(a.label) + "</div>"
        + '<div class="r v">' + esc(MISSING) + '</div><div class="r v">' + esc(MISSING) + '</div><div class="r v">' + esc(MISSING) + "</div>"
        + '<div class="an">' + esc(a.note) + "</div></div>";
    }).join("");
    parts.push('<section class="sect">' + sectionHead("2", "Attribution per fill", "fills + model · " + vm.stamp)
      + '<div class="lcard">'
      + cardHead("Predicted vs realized", '<span class="lcard-num">0 fills</span>', "faint")
      + '<div class="arow arow--head"><div></div><div class="r">Predicted</div><div class="r">Realized</div>'
      + '<div class="r">Gap</div><div>Explanation</div></div>' + attr
      + '<div class="empty empty--row">' + stardot("faint", "sm") + "<p>" + esc(vm.sentence)
      + '</p><span class="stamp">fills · ' + esc(vm.stamp) + "</span></div></div></section>");

    var filters = vm.filters.map(function (g) {
      var meta = Array.isArray(g.meta) ? g.meta : [];
      return '<div class="filtergroup"><span class="label"'
        + (g.hint ? ' title="' + esc(g.hint) + '"' : "") + ">" + esc(g.label) + "</span>"
        + '<div class="filters" data-list="tx-list" aria-label="Filter transactions by '
        + esc(g.label.toLowerCase()) + '">' + g.opts.map(function (o, i) {
          var m = meta[i] || {};
          // the research class is marked wherever it is named, so a reader
          // never takes "Equities" here for something that will be traded
          var tag = m.tag ? '<span class="actag actag--sm" title="' + esc(m.tag_meaning) + '">'
            + esc(m.tag) + "</span>" : "";
          // a group may set its own filter values (the class group uses ids);
          // otherwise the label is the value, as every group did before
          var val = Array.isArray(g.vals) ? g.vals[i] : (i === 0 ? "" : o);
          return '<button class="filter" type="button" aria-pressed="' + (i === 0 ? "true" : "false")
            + '" data-key="' + (i === 0 ? "all" : esc(g.key)) + '" data-val="' + esc(val) + '">'
            + esc(o) + tag + "</button>";
        }).join("") + "</div></div>";
    }).join("");
    parts.push('<section class="sect">' + sectionHead("3", "All-time transactions", "ledger · " + vm.stamp)
      + '<div class="lcard">'
      + '<div class="filterbar">' + filters + '<span class="grow"></span><span class="lcard-num">0 of 0 transactions</span></div>'
      + '<div class="txrow txrow--head"><div>Time</div><div>Strategy</div><div>District</div><div>Instrument</div>'
      + '<div>Book</div><div>Side</div><div class="r">Size</div><div class="r">Price</div><div class="r">Fees</div></div>'
      + '<div id="tx-list"><p class="sb-empty sb-empty--filter" hidden></p>'
      + '<div class="empty">' + stardot("faint") + "<p>" + esc(vm.sentence) + "</p>"
      + '<span class="stamp">' + esc(vm.stamp) + "</span></div></div></div></section>");

    var limits = vm.limits.map(function (l) {
      return '<div class="lrow2"><div class="n">' + esc(l.label) + '</div><div class="usage"></div>'
        + '<div class="r v">' + esc(MISSING) + '</div><div class="r v">' + esc(MISSING) + "</div></div>";
    }).join("");
    var states = vm.states.map(function (s) {
      return '<div class="strow"><div class="n"><span>' + esc(s.label) + '</span><span class="sub">' + esc(s.note) + "</span></div>"
        + '<div class="r v v--empty">' + esc(s.value) + '</div><div class="r stamp">' + esc(s.stamp) + "</div></div>";
    }).join("");
    parts.push('<section class="sect">' + sectionHead("4", "Risk", "risk engine · displayed, not controllable")
      + '<div class="rgrid">'
      + '<div class="lcard">' + cardHead("Limits vs usage", "", "faint")
      + '<div class="lrow2 lrow2--head"><div>Limit</div><div>Usage</div><div class="r">Used</div><div class="r">Cap</div></div>'
      + limits
      + '<div class="empty empty--row">' + stardot("faint", "sm") + "<p>" + esc(vm.sentence)
      + '</p><span class="stamp">caps set at arming</span></div></div>'
      + '<div class="lcard">' + cardHead("States", "", "faint") + states
      + '<p class="card-note">Limits live in risk.yaml and change only by a human instruction recorded in DECISIONS.md. '
      + "Nothing on this page can arm a pod.</p></div>"
      + "</div></section>");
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
    alertChip: alertChip,
    alertBoard: alertBoard,
    titlebar: titlebar,
    quantbot: quantbot,
    absent: absent,
    card: card,
    atlasPage: atlasPage,
    scoreboardHtml: scoreboardHtml,
    ledgerPage: ledgerPage,
    researchPage: researchPage,
    dataPage: dataPageHtml,
    testingPage: testingPage,
    graveyardPage: graveyardPage,
    tradingPage: tradingPage,
    observatorySection: observatorySection
  };
});
