/* The Capitol — pure view-model functions.
 *
 * Every function here is pure: snapshot JSON (already parsed) in, plain data
 * out. No DOM, no fetch, no clock — "now" is always passed in. That is what
 * makes the whole surface testable from Python/node with no browser, and it
 * is why tests/capitol_site/mirror.py can mirror it exactly.
 *
 * Honesty invariants encoded here, not in the renderers:
 *   - a value that is absent renders as CAPITOL_RULES.missing ("—"), never 0;
 *   - "empty" (the source works and holds nothing) and "unavailable" (we could
 *     not look) are carried through as distinct states, never collapsed;
 *   - a file that is missing or malformed is "unknown", which presents as
 *     could-not-read, never as all-clear.
 */
(function (root, factory) {
  var rules = (typeof require !== "undefined" && typeof module !== "undefined")
    ? require("./rules.js")
    : root.CAPITOL_RULES;
  var api = factory(rules);
  if (typeof module !== "undefined" && module.exports) { module.exports = api; }
  root.CapitolVM = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (RULES) {
  "use strict";

  var MISSING = RULES.missing;

  // ---------------------------------------------------------------- helpers

  function isObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function isNumber(v) {
    return typeof v === "number" && isFinite(v);
  }

  /** A number, or the em dash. NEVER a zero standing in for "unknown". */
  function num(v, decimals, suffix) {
    if (!isNumber(v)) { return MISSING; }
    var s = (typeof decimals === "number") ? v.toFixed(decimals) : String(v);
    return suffix ? s + suffix : s;
  }

  /** An integer with thousands separators, or the em dash. */
  function count(v) {
    if (!isNumber(v)) { return MISSING; }
    return Math.round(v).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  /** A string, or the em dash. Blank strings are missing, not empty content. */
  function text(v) {
    if (typeof v !== "string") { return MISSING; }
    var t = v.trim();
    return t === "" ? MISSING : t;
  }

  /**
   * HTML-escape. Every value that reaches markup goes through this — snapshot
   * text is data, and a mechanism paragraph is verbatim author prose that may
   * contain anything at all.
   */
  function esc(v) {
    var s = (v === null || v === undefined) ? "" : String(v);
    return s.replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function statusPresentation(status) {
    return RULES.status[status] || RULES.status.unknown;
  }

  /**
   * Unwrap the v1 envelope defensively. A file that never loaded, is not an
   * object, or carries an unknown status becomes state "unknown" — which the
   * status table presents as COULD NOT READ. It is never silently "empty".
   */
  function envelope(raw, name) {
    var base = {
      name: name || MISSING,
      state: "unknown",
      note: "",
      data: {},
      provenance: {},
      schema_version: null,
      malformed: true
    };
    if (!isObject(raw)) {
      base.note = "snapshot file missing or unreadable";
      return base;
    }
    var prov = isObject(raw.provenance) ? raw.provenance : {};
    var status = prov.status;
    var known = (status === "live" || status === "empty" || status === "unavailable");
    return {
      name: typeof raw.name === "string" ? raw.name : (name || MISSING),
      state: known ? status : "unknown",
      note: typeof prov.note === "string" ? prov.note : "",
      data: isObject(raw.data) ? raw.data : {},
      provenance: prov,
      schema_version: isNumber(raw.schema_version) ? raw.schema_version : null,
      malformed: !known
    };
  }

  // -------------------------------------------------------------- freshness

  function parseUtc(s) {
    if (typeof s !== "string" || s.trim() === "") { return null; }
    var ms = Date.parse(s);
    return isNaN(ms) ? null : ms;
  }

  function humanAge(hours) {
    if (!isNumber(hours) || hours < 0) { return MISSING; }
    var total = Math.floor(hours * 60);
    var d = Math.floor(total / 1440);
    var h = Math.floor((total % 1440) / 60);
    var m = total % 60;
    if (d > 0) { return d + "d " + h + "h ago"; }
    if (h > 0) { return h + "h " + m + "m ago"; }
    return m + "m ago";
  }

  /**
   * The banner every page carries. A stale green is worse than no green, so
   * an unparseable or absent generated_at_utc is RED, not silent.
   */
  function freshness(metaRaw, nowIso) {
    var env = envelope(metaRaw, "meta");
    var generated = parseUtc(env.provenance.generated_at_utc);
    var now = parseUtc(nowIso);
    if (generated === null || now === null) {
      var u = RULES.freshness.unknown;
      return {
        tone: u.tone,
        label: u.label,
        age_hours: null,
        age_text: MISSING,
        generated_at: text(env.provenance.generated_at_utc),
        detail: u.detail
      };
    }
    var hours = (now - generated) / 3600000;
    var band = RULES.freshness.bands.ok;
    if (hours >= RULES.freshness.red_after_hours) { band = RULES.freshness.bands.red; }
    else if (hours >= RULES.freshness.amber_after_hours) { band = RULES.freshness.bands.amber; }
    return {
      tone: band.tone,
      label: band.label,
      age_hours: hours,
      age_text: humanAge(hours),
      generated_at: text(env.provenance.generated_at_utc),
      detail: "Snapshot written " + humanAge(hours) + ". Amber past "
        + RULES.freshness.amber_after_hours + "h, red past "
        + RULES.freshness.red_after_hours + "h."
    };
  }

  // ------------------------------------------------------------- arena map

  /** FNV-1a over a string — a stable hash so the map is deterministic. */
  function hash32(s) {
    var h = 0x811c9dc5;
    for (var i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0;
    }
    return h >>> 0;
  }

  /** Deterministic unit float in [0,1) from a seed string. */
  function unit(seed) {
    return hash32(seed) / 4294967296;
  }

  /**
   * A snapshot may only ever point at a page this site actually ships. Two
   * gates, both required: the shape must be a bare local .html (so no
   * "https://…", no protocol-relative "//host", no path traversal can enter
   * the DOM from data), and the page must exist in RULES.pages (so the map
   * never offers a link into a 404 for a view a later round will add).
   */
  function safeHref(href) {
    if (typeof href !== "string") { return null; }
    if (!new RegExp(RULES.href_pattern).test(href)) { return null; }
    var base = href.split("#")[0];
    if (base === "") { return href; }  // same-page fragment: local by definition
    return RULES.pages.indexOf(base) === -1 ? null : href;
  }

  /**
   * The Arena Map view-model: the ring of zones plus the Cornucopia burst.
   * Geometry lives in arenamap.js; this decides what is TRUE about each zone.
   *
   * `nowIso` is accepted and deliberately unused: "touched in the last 24h"
   * is decided by the EXPORTER, which knows each record's timestamp, and
   * arrives here already baked into a dot's `kind: "accent"`. Recomputing it
   * in the browser against the viewer's clock would make the same snapshot
   * draw two different pictures on two machines.
   */
  function arenaMap(raw, nowIso) {  // eslint-disable-line no-unused-vars
    var env = envelope(raw, "arena_map");
    var centerRaw = isObject(env.data.center) ? env.data.center : {};
    var zonesRaw = Array.isArray(env.data.zones) ? env.data.zones : [];

    var center = {
      label: text(centerRaw.label) === MISSING ? "Cornucopia" : centerRaw.label.trim(),
      sublabel: text(centerRaw.sublabel),
      motes: isNumber(centerRaw.motes) ? Math.max(0, Math.round(centerRaw.motes)) : null,
      motes_text: count(centerRaw.motes),
      state: RULES.zone_states[centerRaw.state] ? centerRaw.state : "dark"
    };

    var zones = zonesRaw.map(function (z, i) {
      var zz = isObject(z) ? z : {};
      var dotsRaw = Array.isArray(zz.dots) ? zz.dots : [];
      var dots = dotsRaw.map(function (d, j) {
        var dd = isObject(d) ? d : {};
        var kind = RULES.dots[dd.kind] ? dd.kind : "hollow";
        return {
          kind: kind,
          label: text(dd.label),
          milestone: text(dd.milestone),
          href: safeHref(dd.href),
          seed: String(zz.id || ("zone" + i)) + ":" + j + ":" + (typeof dd.label === "string" ? dd.label : "")
        };
      });
      var counts = {filled: 0, hollow: 0, accent: 0};
      dots.forEach(function (d) { counts[d.kind] += 1; });
      var state = RULES.zone_states[zz.state] ? zz.state : "dark";
      return {
        id: text(zz.id) === MISSING ? ("zone_" + i) : zz.id.trim(),
        label: text(zz.label),
        sublabel: text(zz.sublabel),
        href: safeHref(zz.href),
        // The snapshot named a destination this site does not ship yet. Say so
        // rather than silently dropping the link or offering a dead one.
        page_pending: typeof zz.href === "string" && zz.href.trim() !== "" && safeHref(zz.href) === null,
        state: state,
        state_label: RULES.zone_states[state].label,
        tone: RULES.zone_states[state].tone,
        milestone: text(zz.milestone),
        dots: dots,
        counts: counts
      };
    });

    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      center: center,
      zones: zones,
      // The map is a picture of a real set of records; when the file itself
      // could not be read we say so instead of drawing an empty sky.
      readable: env.state !== "unknown" && env.state !== "unavailable"
    };
  }

  // --------------------------------------------------------------- cockpit

  /**
   * Four independent tiles. Each is built from ONE source; a throw or a
   * missing file inside one tile can never blank the others — the caller
   * wraps each builder, and a failed builder yields the could-not-read tile.
   */
  function tile(id, title, builder) {
    try {
      var t = builder();
      t.id = id;
      t.title = title;
      return t;
    } catch (e) {
      return {
        id: id,
        title: title,
        state: "unknown",
        status: statusPresentation("unknown"),
        headline: MISSING,
        lines: [],
        note: "this tile failed to build from its snapshot; the rest of the page is unaffected"
      };
    }
  }

  function qcTile(cornucopiaRaw) {
    var env = envelope(cornucopiaRaw, "cornucopia");
    var latest = isObject(env.data.latest_report) ? env.data.latest_report : {};
    var hasReport = typeof latest.date === "string" && latest.date.trim() !== "";
    var verdict = MISSING;
    if (hasReport && typeof latest.ok === "boolean") { verdict = latest.ok ? "PASS" : "FAIL"; }
    return {
      state: env.state,
      status: statusPresentation(env.state),
      headline: verdict,
      note: env.note,
      lines: [
        {k: "report date", v: text(latest.date)},
        {k: "gaps found", v: count(latest.gap_count)},
        {k: "missing feeds", v: Array.isArray(latest.missing_feeds) && latest.missing_feeds.length
            ? latest.missing_feeds.join(", ") : (env.state === "live" ? "none" : MISSING)}
      ],
      tone: verdict === "PASS" ? "ok" : (verdict === "FAIL" ? "bad" : statusPresentation(env.state).tone)
    };
  }

  function clockTile(metaRaw) {
    var env = envelope(metaRaw, "meta");
    var clock = isObject(env.data.clock) ? env.data.clock : {};
    var elapsed = isNumber(clock.elapsed_hours) ? clock.elapsed_hours : null;
    var target = RULES.freshness.red_after_hours; // 72h — the acceptance window
    var frac = elapsed === null ? null : Math.max(0, Math.min(1, elapsed / target));
    var remaining = elapsed === null ? null : Math.max(0, target - elapsed);
    var accepted = clock.accepted === true;
    return {
      state: env.state,
      status: statusPresentation(env.state),
      headline: elapsed === null ? MISSING : num(elapsed, 1) + "h / " + target + "h",
      fraction: frac,
      accepted: accepted,
      note: env.note,
      // meta.json's note describes the whole export, not this clock, so the
      // tile carries its own milestone sentence for the awaiting state.
      milestone: "the recorder opens an unbroken window and meta.json starts reporting the clock",
      lines: [
        {k: "started", v: text(clock.started_utc)},
        {k: "completes", v: text(clock.completes_utc)},
        {k: "remaining", v: remaining === null ? MISSING : num(remaining, 1, "h")},
        {k: "accepted", v: elapsed === null && !accepted ? MISSING : (accepted ? "yes" : "not yet")}
      ],
      tone: accepted ? "ok" : (elapsed === null ? statusPresentation(env.state).tone : "warn")
    };
  }

  function spendTile(spendRaw) {
    var env = envelope(spendRaw, "spend");
    var months = Array.isArray(env.data.months) ? env.data.months : [];
    var last = months.length ? months[months.length - 1] : {};
    var runRate = isNumber(env.data.run_rate_usd) ? env.data.run_rate_usd : null;
    var streak = isNumber(env.data.streak_months) ? env.data.streak_months : null;
    var tripped = env.data.gate_tripped === true;
    var malformed = Array.isArray(env.data.malformed_lines) ? env.data.malformed_lines : [];
    var gate = RULES.d012_gate;
    // The meter is D-012's streak (three qualifying months), not a budget.
    // With no streak reported there is no fraction — and no invented zero.
    var fraction = streak === null ? null : Math.max(0, Math.min(1, streak / gate.months_required));
    return {
      state: env.state,
      status: statusPresentation(env.state),
      headline: runRate === null ? MISSING : "$" + num(runRate, 0) + "/mo",
      note: env.note,
      fraction: fraction,
      gate_plain: gate.plain,
      lines: [
        {k: "latest month", v: text(last && last.month)},
        {k: "that month", v: isObject(last) && isNumber(last.total_usd) ? "$" + num(last.total_usd, 2) : MISSING},
        {k: "D-012 gate", v: env.state === "live" ? (tripped ? "TRIPPED" : "not tripped") : MISSING},
        {k: "qualifying streak", v: streak === null
            ? MISSING : streak + " of " + gate.months_required + " months over $" + gate.threshold_usd},
        {k: "malformed ledger lines", v: env.state === "live" ? String(malformed.length) : MISSING}
      ],
      malformed_lines: malformed,
      tone: tripped ? "warn" : statusPresentation(env.state).tone
    };
  }

  function trialsTile(trialsRaw) {
    var env = envelope(trialsRaw, "trials");
    var n = isNumber(env.data.global_n) ? env.data.global_n : null;
    // "We could not look" must never render as "no experiments have run".
    var headline = (env.state === "unavailable" || env.state === "unknown") ? MISSING : count(env.data.global_n);
    return {
      state: env.state,
      status: statusPresentation(env.state),
      headline: headline,
      note: env.note,
      lines: [
        {k: "counter of record", v: text(env.data.counter_of_record)},
        {k: "scopes counted", v: Array.isArray(env.data.by_scope) && (env.state === "live" || env.state === "empty")
            ? String(env.data.by_scope.length) : MISSING}
      ],
      value: (env.state === "unavailable" || env.state === "unknown") ? null : n,
      tone: statusPresentation(env.state).tone
    };
  }

  function cockpit(files) {
    var f = files || {};
    return [
      tile("qc", "Nightly QC verdict", function () { return qcTile(f.cornucopia); }),
      tile("clock", "The 72h clock", function () { return clockTile(f.meta); }),
      tile("spend", "Spend & the D-012 gate", function () { return spendTile(f.spend); }),
      tile("trials", "The sacred N", function () { return trialsTile(f.trials); })
    ];
  }

  // -------------------------------------------------------------- tributes

  function tributes(raw) {
    var env = envelope(raw, "tributes");
    var rows = Array.isArray(env.data.tributes) ? env.data.tributes : [];
    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      milestone: env.state === "empty"
        ? (env.note || "No tribute has been registered yet.")
        : "",
      cards: rows.map(function (t) {
        var tt = isObject(t) ? t : {};
        var kill = isObject(tt.kill_criteria) ? tt.kill_criteria : {};
        return {
          id: text(tt.id),
          name: text(tt.name),
          status: text(tt.status),
          family: text(tt.family),
          district: text(tt.district),
          // VERBATIM. Never truncated, never summarised, never re-wrapped.
          mechanism: typeof tt.mechanism === "string" ? tt.mechanism : "",
          mechanism_present: typeof tt.mechanism === "string" && tt.mechanism.trim() !== "",
          predicted_sign: text(tt.predicted_sign),
          horizon: text(tt.horizon),
          holdout_period: text(tt.holdout_period),
          trials_at_entry: count(tt.trials_at_entry),
          manifest_path: text(tt.manifest_path),
          kill_criteria: Object.keys(kill).sort().map(function (k) {
            var v = kill[k];
            return {k: k, v: isNumber(v) ? num(v) : text(v)};
          })
        };
      })
    };
  }

  // -------------------------------------------------- factors (SPEC §11)

  //: D1's four-factor slate, in the order ``factors.exposures.FACTOR_NAMES``
  //: declares it (market, size, momentum, carry) — the only names this page
  //: knows how to read a loading for.
  var FACTOR_NAMES = ["market", "size", "momentum", "carry"];

  /** One tribute's factor attribution card, or the honest reason there isn't one. */
  function factorCard(raw) {
    var f = isObject(raw) ? raw : {};
    if (f.ran !== true) {
      return {ran: false, error: text(f.error)};
    }
    var loadings = isObject(f.loadings) ? f.loadings : {};
    var largest = null;
    FACTOR_NAMES.forEach(function (name) {
      var v = loadings[name];
      if (!isNumber(v)) { return; }
      if (largest === null || Math.abs(v) > Math.abs(largest.value)) {
        largest = {name: name, value: v};
      }
    });
    var rsq = isNumber(f.r_squared) ? Math.max(0, Math.min(1, f.r_squared)) : null;
    return {
      ran: true,
      alpha: num(f.alpha, 4),
      r_squared: num(f.r_squared, 3),
      r_squared_pct: rsq === null ? null : Math.round(rsq * 1000) / 10,
      is_repackaged_beta: f.is_repackaged_beta === true,
      largest_exposure: largest
        ? {name: largest.name, value: num(largest.value, 3)}
        : null,
      n_periods: count(f.n_periods)
    };
  }

  /**
   * SPEC §11 factor attribution (D-010: a report, never a verdict input),
   * keyed by tribute id so ``tributesSection`` can look one up per card. A
   * tribute id with no entry here is not "unavailable" or an error — it is
   * simply a tribute the funnel has not filed an attribution artifact for
   * yet (not judged, or judged before this track existed), and the renderer
   * reads that absence honestly rather than inventing a row.
   */
  function factors(raw) {
    var env = envelope(raw, "factors");
    var rows = Array.isArray(env.data.factors) ? env.data.factors : [];
    var byTribute = {};
    rows.forEach(function (row) {
      var rr = isObject(row) ? row : {};
      var id = text(rr.tribute_id);
      if (id === MISSING) { return; }
      byTribute[id] = factorCard(rr);
    });
    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      byTribute: byTribute
    };
  }

  // ------------------------------------------------------- dsr (RULES §2)

  /**
   * One judged tribute's row from the nightly standing re-check
   * (``flows.dsr_recheck_flow``, CONTRACT `dsr.json` v1.6, D-137 C22).
   *
   * CONTRACT rule 5 holds here exactly as it does everywhere else: the
   * numeric "today" columns are OMITTED, never `null`, whenever a tribute
   * could not be recomputed — "not recomputed" (renders `—`) and "recomputed
   * to zero" are different facts about a tribute's bar, and this function
   * must not blur them by inventing either a dash for a real zero or a zero
   * for an unreadable row.
   */
  function dsrRow(raw) {
    var r = isObject(raw) ? raw : {};
    var status = typeof r.status === "string" ? r.status : "";
    return {
      tribute_id: text(r.tribute_id),
      status: status,
      chip: RULES.dsr_status[status] || RULES.dsr_status.unknown,
      family: text(r.family),
      district: text(r.district),
      n_at_judgment: isNumber(r.n_at_judgment) ? count(r.n_at_judgment) : MISSING,
      dsr_at_judgment: isNumber(r.dsr_at_judgment) ? num(r.dsr_at_judgment, 2) : MISSING,
      n_today: isNumber(r.n_today) ? count(r.n_today) : MISSING,
      dsr_today: isNumber(r.dsr_today) ? num(r.dsr_today, 2) : MISSING,
      frozen: r.frozen === true,
      detail: text(r.detail)
    };
  }

  /**
   * RULES §2's DSR bar is a STANDING condition, never a one-time check at
   * judgment: every later trial anyone spends in the same family+district
   * scope raises N and can push an already-judged tribute below 0.80 with no
   * new evidence about it. This is the nightly sweep's own view of that,
   * distinct from (and never folded into) `verdictsModel`'s judgment-time
   * gates, for the same reason `factors` stays a separate file from
   * `verdicts` (D-010): the two must be free to disagree about which
   * tributes they carry without either file lying about the other.
   */
  function dsr(raw) {
    var env = envelope(raw, "dsr");
    var rows = Array.isArray(env.data.rows) ? env.data.rows : [];
    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      rows: rows.map(dsrRow),
      stamp: stampText("dsr recheck", env)
    };
  }

  // ----------------------------------------------------------- calibration

  function calibration(raw) {
    var env = envelope(raw, "calibration");
    var symbols = Array.isArray(env.data.symbols) ? env.data.symbols : [];
    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      symbols: symbols.map(function (s) {
        var ss = isObject(s) ? s : {};
        var fields = Array.isArray(ss.fields) ? ss.fields : [];
        return {
          symbol: text(ss.symbol),
          fields: fields.map(function (f) {
            var ff = isObject(f) ? f : {};
            var key = typeof ff.status === "string" ? ff.status : "";
            var chip = RULES.calibration_status[key] || {
              tone: "unavailable",
              label: "UNRECOGNISED STATUS",
              plain: "this status is not one the site knows how to explain; treat it as unread"
            };
            return {
              field: text(ff.field),
              guess: isNumber(ff.guess) ? num(ff.guess) : text(ff.guess),
              measured: isNumber(ff.measured) ? num(ff.measured) : text(ff.measured),
              applied: isNumber(ff.applied) ? num(ff.applied) : text(ff.applied),
              status: key,
              chip: chip,
              reason: text(ff.reason)
            };
          })
        };
      })
    };
  }

  // --------------------------------------------------------------- fillsim

  function fillsim(raw) {
    var env = envelope(raw, "fillsim");
    var symbols = Array.isArray(env.data.symbols) ? env.data.symbols : [];
    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      root_cause: text(env.data.root_cause),
      report_path: text(env.data.report_path),
      symbols: symbols.map(function (s) {
        var ss = isObject(s) ? s : {};
        var v = typeof ss.verdict === "string" ? ss.verdict : "";
        var vp = RULES.fillsim_verdict[v] || {
          tone: "unavailable",
          plain: "this verdict is not one the site knows how to explain"
        };
        var pct = isNumber(ss.clean_pct) ? ss.clean_pct : null;
        return {
          symbol: text(ss.symbol),
          verdict: v === "" ? MISSING : v,
          verdict_tone: vp.tone,
          verdict_plain: vp.plain,
          sweeps: count(ss.sweeps),
          clean: count(ss.clean),
          clean_pct: pct === null ? MISSING : num(pct, 1, "%"),
          // The bar is the point of the page: 1.8% must LOOK like 1.8%.
          clean_fraction: pct === null ? null : Math.max(0, Math.min(1, pct / 100)),
          median_optimism_bps: isNumber(ss.median_optimism_bps) ? num(ss.median_optimism_bps, 3) : MISSING,
          mean_optimism_bps: isNumber(ss.mean_optimism_bps) ? num(ss.mean_optimism_bps, 3) : MISSING,
          pct_optimistic: isNumber(ss.pct_optimistic) ? num(ss.pct_optimistic, 1, "%") : MISSING
        };
      })
    };
  }

  // ------------------------------------------------------------ safeguards

  function safeguards(raw) {
    var env = envelope(raw, "safeguards");
    var suites = Array.isArray(env.data.suites) ? env.data.suites : [];
    var findings = Array.isArray(env.data.findings) ? env.data.findings : [];
    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      suites: suites.map(function (s) {
        var ss = isObject(s) ? s : {};
        var key = typeof ss.status === "string" ? ss.status : "";
        return {
          name: text(ss.name),
          source: text(ss.source),
          status: key,
          chip: RULES.suite_status[key] || RULES.suite_status.unknown
        };
      }),
      findings: findings.map(function (f) {
        var ff = isObject(f) ? f : {};
        var key = typeof ff.status === "string" ? ff.status : "";
        return {
          id: text(ff.id),
          title: text(ff.title),
          severity: text(ff.severity),
          where: text(ff.where),
          closed_by: text(ff.closed_by),
          status: key,
          chip: RULES.finding_status[key] || RULES.suite_status.unknown
        };
      })
    };
  }

  // ---------------------------------------------------------- observatory

  /**
   * A sub-section's own status, when the file carries one (D-154's per-item
   * pattern, applied per-section here): a `live` snapshot's `regime` /
   * `hysteresis` / `counterfactual` blocks each read a different journal and
   * say so themselves. When the whole file is NOT live, those blocks are
   * empty objects with no status of their own — mirror the file's state
   * rather than reading "unknown" off a block that was never asked.
   */
  function _sectionStatus(section, topState) {
    var s = section.status;
    return (typeof s === "string" && RULES.status[s]) ? s : topState;
  }

  /** A section's own note, or the file's — never the bare em dash when a real
   * reason exists one level up (the whole-file note IS the reason when a
   * section carries no independent status of its own). */
  function _sectionNote(section, topNote) {
    var n = typeof section.note === "string" ? section.note.trim() : "";
    return n !== "" ? n : topNote;
  }

  function observatory(raw) {
    var env = envelope(raw, "observatory");
    var data = env.data;
    var tilt = isObject(data.tilt_table) ? data.tilt_table : {};
    var regimeRaw = isObject(data.regime) ? data.regime : {};
    var hystRaw = isObject(data.hysteresis) ? data.hysteresis : {};
    var cfRaw = isObject(data.counterfactual) ? data.counterfactual : {};

    var regimeState = _sectionStatus(regimeRaw, env.state);
    var hystState = _sectionStatus(hystRaw, env.state);
    var cfState = _sectionStatus(cfRaw, env.state);

    var rows = Array.isArray(tilt.rows) ? tilt.rows : [];
    var persistenceDays = isNumber(hystRaw.persistence_days_required) ? hystRaw.persistence_days_required
      : (isNumber(tilt.persistence_days_required) ? tilt.persistence_days_required : null);
    var minDaysBetween = isNumber(hystRaw.min_days_between_rotations) ? hystRaw.min_days_between_rotations
      : (isNumber(tilt.min_days_between_rotations) ? tilt.min_days_between_rotations : null);
    var daysPersisted = isNumber(hystRaw.days_persisted) ? hystRaw.days_persisted : null;
    var fraction = (persistenceDays && daysPersisted !== null)
      ? Math.max(0, Math.min(1, daysPersisted / persistenceDays)) : null;

    var series = Array.isArray(cfRaw.series) ? cfRaw.series : [];
    var labelKey = typeof regimeRaw.label === "string" ? regimeRaw.label : "";

    return {
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      tilt_table: {
        rows: rows.map(function (r) {
          var rr = isObject(r) ? r : {};
          return {regime: text(rr.regime), gross: text(rr.gross), family_tilts: text(rr.family_tilts)};
        }),
        hysteresis_text: text(tilt.hysteresis_text),
        is_placeholder: tilt.is_placeholder === true,
        placeholder_note: text(tilt.placeholder_note),
        persistence_days_required: persistenceDays,
        min_days_between_rotations: minDaysBetween
      },
      regime: {
        state: regimeState,
        status: statusPresentation(regimeState),
        note: _sectionNote(regimeRaw, env.note),
        label_key: labelKey,
        label: (RULES.regime_labels[labelKey] || {}).label || (labelKey === "" ? MISSING : labelKey),
        label_plain: (RULES.regime_labels[labelKey] || {}).plain || "",
        label_tone: (RULES.regime_labels[labelKey] || {}).tone || "neutral",
        confidence: isNumber(regimeRaw.confidence) ? num(regimeRaw.confidence, 3) : MISSING,
        confidence_fraction: isNumber(regimeRaw.confidence)
          ? Math.max(0, Math.min(1, regimeRaw.confidence)) : null,
        as_of: text(regimeRaw.as_of),
        known_ts: text(regimeRaw.known_ts),
        explanation: text(regimeRaw.explanation)
      },
      hysteresis: {
        state: hystState,
        status: statusPresentation(hystState),
        note: _sectionNote(hystRaw, env.note),
        persistence_days_required: persistenceDays,
        min_days_between_rotations: minDaysBetween,
        days_persisted: daysPersisted,
        fraction: fraction,
        eligible: hystRaw.eligible_for_tilt === true,
        reason: text(hystRaw.reason),
        candidate_regime: text(hystRaw.candidate_regime),
        effective_regime: text(hystRaw.effective_regime),
        earliest_persistence_met_date: text(hystRaw.earliest_persistence_met_date)
      },
      counterfactual: {
        state: cfState,
        status: statusPresentation(cfState),
        note: _sectionNote(cfRaw, env.note),
        series: series.map(function (row) {
          var rr = isObject(row) ? row : {};
          return {
            known_ts: text(rr.known_ts),
            dynamic_equity: isNumber(rr.dynamic_equity) ? rr.dynamic_equity : null,
            static_equity: isNumber(rr.static_equity) ? rr.static_equity : null,
            gap: isNumber(rr.dynamic_minus_static) ? rr.dynamic_minus_static : null
          };
        }),
        gap: isNumber(cfRaw.gap) ? num(cfRaw.gap, 4) : MISSING
      }
    };
  }

  // ---------------------------------------------------------- empty frames

  /**
   * A view that no record can light yet. It states the milestone rather than
   * showing a blank panel — and if its source is unavailable it says THAT
   * instead, because "no verdict yet" and "we could not read verdicts" are
   * different facts.
   */
  function emptyFrame(key, sourceRaw, sourceName) {
    var frame = RULES.empty_frames[key] || {title: key, sub: "", milestone: ""};
    var env = envelope(sourceRaw, sourceName || key);
    return {
      title: frame.title,
      sub: frame.sub,
      milestone: frame.milestone,
      state: env.state,
      status: statusPresentation(env.state),
      note: env.note,
      source: sourceName || key,
      lit: env.state === "live"
    };
  }


  // ------------------------------------------------------------- incidents

  /**
   * The health ledger: every outage or error the snapshots can PROVE, each
   * with the concrete fix. Three checks, in severity order: the tape's QC
   * verdict, sources the exporter could not read, and snapshot staleness.
   * An `empty` source is NOT an incident — "truthfully nothing yet" is a
   * healthy state. No row is ever invented: a clean board means these
   * checks passed, not that nothing can be wrong.
   */
  function incidents(files, nowIso) {
    var rows = [];

    var qc = qcTile(files.cornucopia);
    if (qc.headline === "FAIL") {
      var gaps = MISSING;
      var feeds = MISSING;
      qc.lines.forEach(function (l) {
        if (l.k === "gaps found") { gaps = l.v; }
        if (l.k === "missing feeds") { feeds = l.v; }
      });
      rows.push({
        id: "qc-fail",
        severity: "bad",
        title: "Nightly QC verdict: FAIL \u2014 " + gaps + " gaps in the tape",
        detail: "The recorded tape has unexplained holes. Missing feeds: " + feeds
          + ". Recording days only count toward acceptance when QC passes, so every "
          + "day in this state is a day that does not count.",
        fix: "On the primary recording node: systemctl status commonwealth-recorder "
          + "(is it running? how many restarts?), then python run_qc.py --once and read "
          + "the report tail. The runbook's QC block (docs/runbook.md) walks the full check."
      });
    } else if (qc.headline === MISSING) {
      rows.push({
        id: "qc-unknown",
        severity: "warn",
        title: "No QC verdict on the tape",
        detail: "The recording has not been audited. Unknown is not the same as clean \u2014 "
          + "the tape may be perfect or full of holes; nobody has looked.",
        fix: "Run python run_qc.py --once on the node that holds the tape, then re-export."
      });
    }

    var env = envelope(files.meta, "meta");
    var list = Array.isArray(env.data.files) ? env.data.files : [];
    list.forEach(function (f) {
      if (isObject(f) && f.status === "unavailable") {
        rows.push({
          id: "unreadable-" + text(f.name),
          severity: "warn",
          title: "\u2018" + text(f.name) + "\u2019 could not be read",
          detail: (typeof f.note === "string" && f.note.trim() !== "")
            ? f.note
            : "the exporter could not read this source and did not say why \u2014 "
              + "which is itself a defect worth chasing.",
          fix: "The note names the missing prerequisite \u2014 supply it, then re-run "
            + "python -m capitol.export on the exporting node."
        });
      }
    });

    var fresh = freshness(files.meta, nowIso);
    if (fresh.age_hours === null || fresh.tone !== "ok") {
      rows.push({
        id: "stale-snapshot",
        severity: fresh.tone === "warn" ? "warn" : "bad",
        title: fresh.age_hours === null
          ? "Snapshot age cannot be determined"
          : "Snapshots are stale \u2014 written " + fresh.age_text,
        detail: "Every number on this site is only as current as the last exporter run. "
          + fresh.detail,
        fix: "On the serving node: python -m capitol.export (a scheduler should be doing "
          + "this \u2014 if the age keeps climbing, the scheduler itself is the outage)."
      });
    }

    var worst = "ok";
    rows.forEach(function (r) {
      if (r.severity === "bad") { worst = "bad"; }
      else if (r.severity === "warn" && worst !== "bad") { worst = "warn"; }
    });
    return {rows: rows, worst: worst, count: rows.length, fresh: fresh};
  }


  // ================================================== the star map (D-140)
  // Everything below serves the seven destinations. Each function takes raw
  // snapshots and returns plain data; nothing here touches the document, and
  // every number that reaches a page came out of a snapshot or a RULE.

  /** Dollars with a real minus sign, or the em dash. Never a zero for unknown. */
  function usd(n) {
    if (!isNumber(n)) { return MISSING; }
    var a = Math.abs(n).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return (n < 0 ? "−$" : "$") + a;
  }
  function signedUsd(n) {
    if (!isNumber(n)) { return MISSING; }
    if (n === 0) { return "$0.00"; }
    return (n > 0 ? "+" : "") + usd(n);
  }
  function humanName(name) {
    return (typeof name === "string" && name.trim() !== "") ? name.trim().replace(/_/g, " ") : MISSING;
  }
  function asOfText(env) {
    var p = isObject(env.provenance) ? env.provenance : {};
    var t = (typeof p.as_of === "string" && p.as_of) ? p.as_of
      : (typeof p.generated_at_utc === "string" ? p.generated_at_utc : "");
    // minutes are enough for a stamp; the provenance footer keeps the seconds
    return t ? t.replace("T", " ").replace(/(:\d\d)(:\d\d(\.\d+)?)?Z$/, "$1 UTC") : MISSING;
  }
  function stampText(source, env) { return source + " · as of " + asOfText(env); }
  function monthLabel(key) {
    var names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    var m = /^(\d{4})-(\d{2})$/.exec(String(key || ""));
    return m ? names[parseInt(m[2], 10) - 1] : text(key);
  }
  /** lit = a real record; faint = not yet; unavailable = could not look. */
  function dotState(env, lit) {
    if (env.state === "unavailable" || env.state === "unknown") { return "unavailable"; }
    return lit ? "lit" : "faint";
  }

  // ------------------------------------------------------------ spend

  function spendModel(spendRaw) {
    var env = envelope(spendRaw, "spend");
    var months = Array.isArray(env.data.months) ? env.data.months : [];
    var running = RULES.running_cost_categories;
    var labels = RULES.spend_category_labels;
    var catTotals = {};
    var allTime = 0;
    var runningTotal = 0;
    var rows = months.map(function (m) {
      var mm = isObject(m) ? m : {};
      var cats = isObject(mm.by_category) ? mm.by_category : {};
      var total = 0;
      var segs = [];
      Object.keys(cats).sort().forEach(function (k) {
        var v = isNumber(cats[k]) ? cats[k] : 0;
        total += v;
        catTotals[k] = (catTotals[k] || 0) + v;
        if (running.indexOf(k) !== -1) { runningTotal += v; }
        segs.push({key: k, label: labels[k] || k, value: v});
      });
      allTime += total;
      return {month: text(mm.month), total: total, segs: segs};
    });
    var ranked = Object.keys(catTotals).sort(function (a, b) { return catTotals[b] - catTotals[a]; });
    var ops = {};
    var cats = ranked.map(function (k, i) {
      ops[k] = [1, 0.7, 0.45, 0.25][Math.min(i, 3)];
      return {key: k, label: labels[k] || k, value: catTotals[k], text: usd(catTotals[k]),
        running: running.indexOf(k) !== -1, op: ops[k]};
    });
    var gateRules = RULES.d012_gate;
    var known = (env.state === "live" || env.state === "empty");
    return {
      env: env,
      state: env.state,
      note: env.note,
      months: rows,
      cats: cats,
      ops: ops,
      all_time: known ? allTime : null,
      running_total: known ? runningTotal : null,
      gate: {
        threshold: isNumber(env.data.threshold_usd) ? env.data.threshold_usd : gateRules.threshold_usd,
        months_required: gateRules.months_required,
        streak: isNumber(env.data.streak_months) ? env.data.streak_months : (known ? 0 : null),
        tripped: env.data.gate_tripped === true,
        run_rate: isNumber(env.data.run_rate_usd) ? env.data.run_rate_usd : null,
        plain: gateRules.plain
      },
      subscriptions: Array.isArray(env.data.subscriptions) ? env.data.subscriptions : null,
      lines: Array.isArray(env.data.lines) ? env.data.lines : null,
      malformed: Array.isArray(env.data.malformed_lines) ? env.data.malformed_lines.map(text) : [],
      stamp: stampText("ledger", env)
    };
  }

  // ---------------------------------------------------------- verdicts

  function verdictsModel(verdictsRaw) {
    var env = envelope(verdictsRaw, "verdicts");
    var rows = Array.isArray(env.data.verdicts) ? env.data.verdicts : [];
    var list = rows.map(function (v) {
      var vv = isObject(v) ? v : {};
      var gates = Array.isArray(vv.gates) ? vv.gates : [];
      var out = (typeof vv.outcome === "string") ? vv.outcome.toLowerCase() : "";
      return {
        tribute_id: text(vv.tribute_id),
        outcome: out === "" ? MISSING : out,
        killed: /kill|dead|grave/.test(out),
        frozen: /cryo|froz/.test(out),
        graduated: /gradu/.test(out),
        dsr: isNumber(vv.dsr) ? vv.dsr : null,
        pbo: isNumber(vv.pbo) ? vv.pbo : null,
        raw_sharpe: isNumber(vv.raw_sharpe) ? vv.raw_sharpe : null,
        n_trials: isNumber(vv.n_trials) ? vv.n_trials : null,
        holdout_status: text(vv.holdout_status),
        gates: gates.map(function (g) {
          var gg = isObject(g) ? g : {};
          return {gate: text(gg.gate), status: (typeof gg.status === "string") ? gg.status.toLowerCase() : "unknown"};
        }),
        blockers: Array.isArray(vv.graduation_blockers) ? vv.graduation_blockers.map(text) : []
      };
    });
    return {
      env: env, state: env.state, note: env.note, list: list,
      killed: list.filter(function (v) { return v.killed; }),
      frozen: list.filter(function (v) { return v.frozen; }),
      graduated: list.filter(function (v) { return v.graduated; })
    };
  }

  // ------------------------------------------------------ destinations

  function destinations(files) {
    var tr = tributes(files.tributes);
    var vd = verdictsModel(files.verdicts);
    var corn = envelope(files.cornucopia, "cornucopia");
    var sp = envelope(files.spend, "spend");
    var frozenTribute = tr.cards.some(function (c) { return /cryo|froz/i.test(c.status); });
    return RULES.destinations.map(function (d) {
      var state = "faint";
      if (d.id === "research") { state = dotState({state: tr.state}, tr.cards.length > 0); }
      else if (d.id === "data") { state = dotState(corn, corn.state === "live"); }
      else if (d.id === "ledger") { state = dotState(sp, sp.state === "live"); }
      else if (d.id === "testing") { state = dotState(vd.env, vd.list.length > 0); }
      else if (d.id === "graveyard") { state = dotState(vd.env, vd.killed.length > 0); }
      else if (d.id === "cryochamber") { state = dotState(vd.env, vd.frozen.length > 0 || frozenTribute); }
      // trading: no snapshot exists for the Village yet — faint by construction.
      var sub = d.sub + (state === "lit" ? "" : " · lights " + d.lights);
      return {
        id: d.id, label: d.label, sub: sub, href: safeHref(d.href) || "#",
        state: state, lit: state === "lit", lights: d.lights
      };
    });
  }

  // -------------------------------------------------------- scoreboard

  function scoreboard(tributesRaw) {
    var env = envelope(tributesRaw, "tributes");
    var tr = tributes(tributesRaw);
    var rows = tr.cards.map(function (c) {
      var st = (c.status === MISSING) ? "draft" : c.status;
      var book = /live|village/i.test(st) ? "live" : (/paper|bench|shadow/i.test(st) ? "paper" : "draft");
      return {
        id: c.id, name: humanName(c.name), family: c.family, district: c.district, status: st, book: book,
        chips: [c.family, c.district, st],
        record: "no record", record_tone: "empty",
        positions: "none · awaits first fill",
        shadow: "none · awaits trial #1",
        tx: 0
      };
    });
    var counts = {All: rows.length, Live: 0, Paper: 0};
    rows.forEach(function (r) {
      if (r.book === "live") { counts.Live += 1; }
      if (r.book === "paper") { counts.Paper += 1; }
      if (r.district !== MISSING) { counts[r.district] = (counts[r.district] || 0) + 1; }
    });
    var filters = ["All", "Live", "Paper"].concat(Object.keys(counts).filter(function (k) {
      return /^D\d$/.test(k);
    }).sort());
    var active = counts.Live + counts.Paper;
    return {
      state: tr.state, note: tr.note, rows: rows, counts: counts, filters: filters, active: active,
      foot: active === 0
        ? "No strategy is trading or shadow-trading yet. Rows light when the first order fills."
        : "Marks come from the venue's public price feed; every figure says live or paper.",
      stamp: stampText("registry", env)
    };
  }

  // ------------------------------------------------------------- Atlas

  function atlas(files, nowIso) {
    var sp = spendModel(files.spend);
    var running = sp.running_total;
    var delta = isNumber(running) ? -running : null;
    // RULES §6: no trading account is funded before Phase 4 acceptance. That
    // is a rule with a paper trail, not a measurement, so $0.00 is honest here.
    var deposited = 0;
    var money = deposited;
    var tone = function (n) { return n === null ? "unavailable" : (n > 0 ? "pos" : (n < 0 ? "neg" : "empty")); };
    return {
      dests: destinations(files),
      board: scoreboard(files.tributes),
      fresh: freshness(files.meta, nowIso),
      alerts: alerts(files),
      dial: {
        money: usd(money),
        money_tone: tone(money),
        delta: delta === null ? MISSING : signedUsd(delta),
        delta_tone: tone(delta),
        stamp: "accounts + ledger · as of " + asOfText(sp.env),
        asof: asOfText(sp.env),
        // the canvas stamps its chrome with the time alone; the date lives in the footer
        asof_short: (function () {
          var m = /(\d\d:\d\d) UTC$/.exec(asOfText(sp.env));
          return m ? m[1] + " UTC" : asOfText(sp.env);
        }()),
        spend_state: sp.state,
        spend_note: sp.note,
        rows: [
          {label: "Deposited", note: "cash moved into trading accounts · RULES §6: $0 until Phase 4 acceptance", value: "$0.00", tone: "empty"},
          {label: "Trading P&L", note: "live, after fees & slippage · awaits first fill", value: "no trades", tone: "empty"},
          {label: "Running costs", note: "VPS, data, fees, operations LLM · building costs excluded (D-136)",
            value: isNumber(running) ? usd(-running) : MISSING, tone: isNumber(running) ? (running > 0 ? "neg" : "empty") : "unavailable"},
          {label: "All-time up/down", note: "deposited + P&L − running costs",
            value: delta === null ? MISSING : signedUsd(delta), tone: tone(delta)}
        ]
      }
    };
  }

  // ------------------------------------------------------------ Ledger

  function ledger(files) {
    var sp = spendModel(files.spend);
    var byMonth = {};
    sp.months.forEach(function (m) { byMonth[m.month] = m; });
    var keys = sp.months.map(function (m) { return m.month; }).filter(function (k) { return k !== MISSING; }).sort();
    var last = keys.length ? keys[keys.length - 1] : null;
    var window = [];
    if (last) {
      var y = parseInt(last.slice(0, 4), 10);
      var mo = parseInt(last.slice(5, 7), 10);
      for (var i = 5; i >= 0; i--) {
        var d = new Date(Date.UTC(y, mo - 1 - i, 1));
        var key = d.getUTCFullYear() + "-" + ("0" + (d.getUTCMonth() + 1)).slice(-2);
        window.push(byMonth[key] || {month: key, total: 0, segs: []});
      }
    }
    var maxTotal = 0;
    window.forEach(function (m) { if (m.total > maxTotal) { maxTotal = m.total; } });
    var H = 64;
    var bars = window.map(function (m) {
      return {
        month: m.month, label: monthLabel(m.month), total: m.total, text: usd(m.total),
        h: maxTotal > 0 ? Math.max(2, Math.round(m.total / maxTotal * H)) : 0,
        zero: m.total === 0,
        segs: m.segs.map(function (sg) {
          return {label: sg.label, h: maxTotal > 0 ? Math.round(sg.value / maxTotal * H) : 0, op: sp.ops[sg.key] || 0.25};
        })
      };
    });
    var llmKeys = ["llm_run", "llm"];
    var latest = last ? byMonth[last] : null;
    var llmLatest = 0;
    if (latest) { latest.segs.forEach(function (sg) { if (llmKeys.indexOf(sg.key) !== -1) { llmLatest += sg.value; } }); }
    var gateValue = isNumber(sp.gate.run_rate) ? sp.gate.run_rate : (latest ? llmLatest : null);
    var pct = (gateValue !== null && sp.gate.threshold > 0) ? Math.max(0, Math.min(1, gateValue / sp.gate.threshold)) : null;
    var slots = [];
    if (last) {
      var yy = parseInt(last.slice(0, 4), 10);
      var mm2 = parseInt(last.slice(5, 7), 10);
      for (var j = 0; j < sp.gate.months_required; j++) {
        var dd = new Date(Date.UTC(yy, mm2 - 1 + j, 1));
        var k2 = dd.getUTCFullYear() + "-" + ("0" + (dd.getUTCMonth() + 1)).slice(-2);
        if (j === 0) {
          slots.push({label: monthLabel(k2), amount: usd(llmLatest),
            pct: sp.gate.threshold > 0 ? Math.min(100, Math.round(llmLatest / sp.gate.threshold * 100)) : 0,
            note: llmLatest >= sp.gate.threshold ? "over the line" : "in progress · " + usd(sp.gate.threshold - llmLatest) + " short",
            await: false});
        } else {
          slots.push({label: monthLabel(k2), amount: MISSING, pct: 0, note: "awaits " + monthLabel(k2), await: true});
        }
      }
    }
    return {
      spend: sp,
      bars: bars,
      window_label: last ? (monthLabel(window[0].month) + "–" + monthLabel(last)) : MISSING,
      all_time_text: sp.all_time === null ? MISSING : usd(sp.all_time),
      running_text: sp.running_total === null ? MISSING : usd(-sp.running_total),
      running_tone: sp.running_total === null ? "unavailable" : (sp.running_total > 0 ? "neg" : "empty"),
      gate: {
        value: gateValue, value_text: gateValue === null ? MISSING : usd(gateValue),
        threshold_text: usd(sp.gate.threshold), pct: pct,
        pct_text: pct === null ? MISSING : (pct * 100).toFixed(1) + "% of this month’s line",
        streak: sp.gate.streak, tripped: sp.gate.tripped, months_required: sp.gate.months_required,
        slots: slots, plain: sp.gate.plain,
        status: sp.gate.tripped ? "open" : "closed",
        latest_label: last ? monthLabel(last) : MISSING
      },
      subscriptions: sp.subscriptions,
      lines: sp.lines,
      asof_short: (function () {
        var t = asOfText(sp.env);
        var m = /(\d\d:\d\d) UTC$/.exec(t);
        return m ? m[1] + " UTC" : t;
      }()),
      lines_total_text: sp.lines ? usd(-sp.lines.reduce(function (a, l) {
        return a + (isObject(l) && isNumber(l.amount_usd) ? l.amount_usd : 0);
      }, 0)) : MISSING,
      stamp: sp.stamp
    };
  }

  // ---------------------------------------------------------- Research

  function research(files) {
    var tr = tributes(files.tributes);
    var reg = envelope(files.registry, "registry");
    var vd = verdictsModel(files.verdicts);
    var hyps = (Array.isArray(reg.data.hypotheses) ? reg.data.hypotheses : []).map(function (h) {
      var hh = isObject(h) ? h : {};
      return {id: text(hh.id), title: text(hh.title), district: text(hh.district), mechanism: text(hh.mechanism),
        sign: text(hh.predicted_sign), added_by: text(hh.added_by), registered: text(hh.registered)};
    });
    var amendments = (Array.isArray(reg.data.amendments) ? reg.data.amendments : []).map(function (a) {
      var aa = isObject(a) ? a : {};
      return {n: isNumber(aa.number) ? count(aa.number) : text(aa.number), date: text(aa.date),
        title: text(aa.title), body: text(aa.summary)};
    });
    var holdout = (Array.isArray(reg.data.holdout) ? reg.data.holdout : []).map(function (h) {
      var hh = isObject(h) ? h : {};
      return {district: text(hh.district), period: text(hh.period)};
    });
    var inArena = tr.cards.filter(function (c) { return /arena|test|sweep/i.test(c.status); }).length;
    return {
      tributes: tr,
      registry: reg,
      hypotheses: hyps,
      amendments: amendments,
      holdout: holdout,
      counts: {hypotheses: hyps.length, tributes: tr.cards.length, amendments: amendments.length},
      path: [
        {label: "registered", count: hyps.length, lit: hyps.length > 0},
        {label: "in arena", count: inArena, lit: inArena > 0},
        {label: "judged", count: vd.list.length, lit: vd.list.length > 0},
        {label: "cryo", count: vd.frozen.length, lit: vd.frozen.length > 0},
        {label: "graveyard", count: vd.killed.length, lit: vd.killed.length > 0}
      ],
      registered_text: text(reg.data.registered_at),
      stamp: stampText("rulebook", reg),
      tstamp: stampText("registry", envelope(files.tributes, "tributes"))
    };
  }

  // -------------------------------------------------------------- Data

  var FEED_STATE_ORDER = {live: 0, late: 1, stale: 1, silent: 2, unknown: 3, never: 4, final: 5, off: 6};
  // States that say nothing about health: a paused channel is a decision, and
  // an event channel that has had its event is finished, not silent (D-151).
  var FEED_STATE_NOT_HEALTH = {off: true, final: true};

  /**
   * One feed row for the Data page. From recorder.json (D-149) the state is
   * the store's own — live / late / silent / off / never, aged against the
   * QC tolerances by the exporter. From cornucopia.json (the nightly audit,
   * the fallback when the recorder snapshot cannot be read) it is the old
   * 24h reading: live / stale / off / unknown.
   */
  function recorderFeed(f, now) {
    var ff = isObject(f) ? f : {};
    var last = parseUtc(ff.last_known_utc);
    // the age is render-time arithmetic like every age on the site; the
    // exporter's age_seconds is only the fallback when the timestamp is absent
    var ageH = (last !== null && now !== null) ? (now - last) / 3600000 : (isNumber(ff.age_seconds) ? ff.age_seconds / 3600 : null);
    var state = typeof ff.state === "string" ? ff.state : "unknown";
    return {venue: text(ff.venue), symbol: text(ff.symbol), channel: text(ff.channel),
      expected: ff.expected === true, last_seen: text(ff.last_known_utc), last_ms: last,
      age_text: ageH === null ? MISSING : humanAge(ageH), state: state, source: "recorder"};
  }
  function nightlyFeed(f, now) {
    var ff = isObject(f) ? f : {};
    var seen = parseUtc(ff.last_seen_utc);
    var ageH = (seen !== null && now !== null) ? (now - seen) / 3600000 : null;
    var state = ff.expected === false ? "off" : (ageH === null ? "unknown" : (ageH <= 24 ? "live" : "stale"));
    return {venue: text(ff.venue), symbol: text(ff.symbol), channel: text(ff.channel),
      expected: ff.expected !== false, last_seen: text(ff.last_seen_utc), last_ms: seen,
      age_text: ageH === null ? MISSING : humanAge(ageH), state: state, source: "nightly"};
  }
  /**
   * venue/channel → asset-class id, from the ONE table in rules.js.
   *
   * Exported because the Trading page's transaction filter classifies rows the
   * same way the Data page classifies feeds (D-154). A second mapping is how
   * the two pages would start naming the world differently, so there is one
   * function and two callers.
   */
  function assetClassFor(venue, channel) {
    var v = String(venue || "").toLowerCase();
    var ch = String(channel || "");
    var classes = RULES.asset_classes;
    for (var i = 0; i < classes.length; i++) {
      var c = classes[i];
      if (c.venues.indexOf(v) !== -1 || c.channels.indexOf(ch) !== -1) { return c.id; }
    }
    return "other";
  }
  function feedClass(f, classes) {
    return assetClassFor(f.venue, f.channel);
  }
  /** The health word for a class, from its feeds' states (paused feeds do not count). */
  function classHealth(feeds, readable) {
    if (!readable) { return {word: "could not read", tone: "unavailable"}; }
    if (!feeds.length) { return {word: "no feed", tone: "empty"}; }
    var counted = feeds.filter(function (f) { return !FEED_STATE_NOT_HEALTH[f.state]; });
    if (!counted.length) {
      return feeds.some(function (f) { return f.state === "final"; })
        ? {word: "settled", tone: "empty"} : {word: "off", tone: "empty"};
    }
    var live = counted.filter(function (f) { return f.state === "live"; }).length;
    if (live === counted.length) { return {word: "recording", tone: "ok"}; }
    if (live > 0) { return {word: "partial", tone: "warn"}; }
    var late = counted.filter(function (f) { return f.state === "late" || f.state === "stale"; }).length;
    if (late === counted.length) { return {word: counted[0].state === "stale" ? "stale" : "late", tone: "warn"}; }
    if (counted.every(function (f) { return f.state === "unknown"; })) { return {word: "unknown", tone: "unavailable"}; }
    return {word: "silent", tone: "bad"};
  }
  function feedSort(a, b) {
    if (a.expected !== b.expected) { return a.expected ? -1 : 1; }
    var sa = FEED_STATE_ORDER[a.state], sb = FEED_STATE_ORDER[b.state];
    if (sa !== sb) { return (sa === undefined ? 9 : sa) - (sb === undefined ? 9 : sb); }
    if (a.symbol !== b.symbol) { return a.symbol < b.symbol ? -1 : 1; }
    return a.channel < b.channel ? -1 : (a.channel > b.channel ? 1 : 0);
  }


  /**
   * The research datasets (datasets.json, D-154) — data District 2 is
   * licensed to QUERY and never records. This is not a feed view and must not
   * borrow feed vocabulary: a dataset is `ready` (a local artefact proves the
   * query runs), `licensed` (credentials configured, nothing pulled yet) or
   * `unavailable` (no credentials on that machine, so the exporter could not
   * look — never "not licensed").
   */
  function researchDatasets(files) {
    var env = envelope(files.datasets, "datasets");
    var readable = env.state === "live" || env.state === "empty";
    var rows = (Array.isArray(env.data.datasets) ? env.data.datasets : []).map(function (d) {
      var dd = isObject(d) ? d : {};
      var state = typeof dd.status === "string" ? dd.status : "unavailable";
      var cov = isObject(dd.coverage) ? dd.coverage : {};
      // counts and date spans only — the licence forbids anything finer, and
      // there is nothing finer in the snapshot to render (D-142)
      var bits = [];
      if (isNumber(cov.listing_intervals)) { bits.push(count(cov.listing_intervals) + " listing intervals"); }
      if (isNumber(cov.distinct_tickers)) { bits.push(count(cov.distinct_tickers) + " distinct tickers"); }
      if (isNumber(cov.with_delisting_date)) { bits.push(count(cov.with_delisting_date) + " with a delisting date"); }
      var span = "";
      if (text(cov.first_listed) !== MISSING && text(cov.last_listed) !== MISSING) {
        span = text(cov.first_listed) + " → " + text(cov.last_listed);
      }
      var hold = isObject(dd.holdout) ? dd.holdout : {};
      return {
        id: text(dd.id), label: text(dd.label), library: text(dd.library),
        what: text(dd.what), used_for: text(dd.used_for),
        access: text(dd.access), note: text(dd.note),
        state: state,
        word: RULES.dataset_state_words[state] || state,
        tone: RULES.dataset_state_tones[state] || "unavailable",
        status_note: typeof dd.status_note === "string" ? dd.status_note : "",
        evidence: text(dd.evidence),
        district: text(dd.district),
        coverage_text: bits.length ? bits.join(" · ") : MISSING,
        span_text: span || MISSING,
        holdout_text: (text(hold.start) !== MISSING && text(hold.end) !== MISSING)
          ? text(hold.start) + " → " + text(hold.end) : MISSING,
        holdout_refused: hold.refused_at_source === true
      };
    });
    var counts = {ready: 0, licensed: 0, unavailable: 0};
    rows.forEach(function (r) { if (counts[r.state] !== undefined) { counts[r.state] += 1; } });
    return {
      state: env.state, note: env.note, readable: readable, rows: rows,
      count: rows.length, counts: counts,
      access: text(env.data.access), sentence: text(env.data.sentence),
      stamp: stampText("research datasets", env)
    };
  }

  // ------------------------------------------------------------- alerts
  //
  // One question, asked on every page: does anything need the operator right
  // now? `alerts.json` has already done the deriving (D-158); this turns it
  // into the chip's word, tone and count. The one rule worth restating here:
  // an unreadable board is `unknown`, never `clear` — "we could not look" and
  // "nothing is wrong" are the two facts this project never collapses.

  function alerts(files) {
    var env = envelope(files && files.alerts, "alerts");
    var data = env.data || {};
    // `live` and `empty` both carry a real answer — the exporter emits live,
    // and a world where nothing has run yet still says WHY in its own state.
    // Only `unavailable` (or a malformed file) is "we could not look".
    var readable = (env.state === "live" || env.state === "empty")
      && typeof data.state === "string";
    var state = readable ? data.state : "unknown";
    var counts = data.counts || {};
    var items = readable && Array.isArray(data.alerts) ? data.alerts : [];
    return {
      readable: readable,
      state: state,
      word: RULES.alert_words[state] || RULES.alert_words.unknown,
      tone: RULES.alert_tones[state] || RULES.alert_tones.unknown,
      blocking: Number(counts.blocking || 0),
      warn: Number(counts.warn || 0),
      count: items.length,
      items: items,
      sentence: readable
        ? (state === "clear" ? RULES.alert_clear_sentence : "")
        : RULES.alert_unknown_sentence,
      note: env.note || "",
      stamp: stampText("alerts", env)
    };
  }

  function dataPage(files, nowIso) {
    var corn = envelope(files.cornucopia, "cornucopia");
    var rec = envelope(files.recorder, "recorder");
    var now = parseUtc(nowIso);
    // the recorder snapshot is the store itself; the nightly report is the
    // fallback view when the store could not be read from this machine
    var recReadable = rec.state === "live" || rec.state === "empty";
    var cornReadable = corn.state === "live" || corn.state === "empty";
    var feeds;
    var feedSource;
    if (recReadable) {
      feeds = (Array.isArray(rec.data.feeds) ? rec.data.feeds : []).map(function (f) { return recorderFeed(f, now); });
      feedSource = "recorder";
    } else {
      feeds = (Array.isArray(corn.data.feeds) ? corn.data.feeds : []).map(function (f) { return nightlyFeed(f, now); });
      feedSource = "nightly";
    }
    var readable = recReadable || cornReadable;
    var researchVm = researchDatasets(files);
    var classes = RULES.asset_classes.map(function (c) {
      var mine = feeds.filter(function (f) { return feedClass(f, RULES.asset_classes) === c.id; }).sort(feedSort);
      var counts = {live: 0, late: 0, silent: 0, off: 0, never: 0, final: 0, stale: 0, unknown: 0};
      var newest = null;
      mine.forEach(function (f) {
        if (counts[f.state] !== undefined) { counts[f.state] += 1; }
        if (!FEED_STATE_NOT_HEALTH[f.state] && f.last_ms !== null && (newest === null || f.last_ms > newest)) { newest = f.last_ms; }
      });
      var groups;
      if (c.grouped_by === "series" && mine.length) {
        var order = [], byKey = {};
        mine.forEach(function (f) {
          var key = f.symbol.split("-")[0] || f.symbol;
          if (!byKey[key]) { byKey[key] = {label: key, feeds: []}; order.push(key); }
          byKey[key].feeds.push(f);
        });
        groups = order.sort().map(function (k) { return {
      label: k, count: byKey[k].feeds.length, feeds: byKey[k].feeds}; });
      } else {
        groups = mine.length ? [{label: "", count: mine.length, feeds: mine}] : [];
      }
      // A research class records nothing, so a recording health word would be
      // a claim about a feed that does not exist. It gets its own word from
      // the rulebook ("not recorded") and its own calm tone, in every data
      // world — including the one where the recorder cannot be read at all,
      // which says nothing whatever about a licensed dataset (D-154).
      var isResearch = c.kind === "research";
      var health = isResearch ? {word: c.health, tone: "research"} : classHealth(mine, readable);
      return {id: c.id, label: c.label, sub: c.sub, district: c.district, lights: c.lights,
        kind: isResearch ? "research" : "feed",
        tag: isResearch ? c.tag : "", tag_meaning: isResearch ? c.tag_meaning : "",
        datasets: isResearch ? researchVm : null,
        feeds: mine, count: mine.length, counts: counts, groups: groups,
        health: health.word, tone: health.tone,
        newest_text: newest === null ? MISSING : (now === null ? MISSING : humanAge((now - newest) / 3600000)),
        newest_iso: newest === null ? "" : new Date(newest).toISOString().replace(/\.\d{3}Z$/, "Z")};
    }).filter(function (c) { return c.id !== "other" || c.count > 0; });
    var live = feeds.filter(function (f) { return f.state === "live"; }).length;
    var newestAll = null;
    feeds.forEach(function (f) { if (!FEED_STATE_NOT_HEALTH[f.state] && f.last_ms !== null && (newestAll === null || f.last_ms > newestAll)) { newestAll = f.last_ms; } });
    var reports = (Array.isArray(corn.data.recent_reports) ? corn.data.recent_reports : []).slice(-40);
    var beats = reports.map(function (r) {
      var rr = isObject(r) ? r : {};
      return {ok: rr.ok === true, date: text(rr.date), gaps: count(rr.gap_count)};
    });
    var latest = isObject(corn.data.latest_report) ? corn.data.latest_report : {};
    var hasReport = typeof latest.date === "string" && latest.date.trim() !== "";
    var verdict = !hasReport ? "unknown" : (latest.ok === true ? "pass" : "fail");
    var meta = envelope(files.meta, "meta");
    var clock = isObject(meta.data.clock) ? meta.data.clock : {};
    return {
      alerts: alerts(files),
      corn: corn,
      recorder: {state: rec.state, note: rec.note, as_of: text(rec.data.as_of), readable: recReadable},
      feed_source: feedSource,
      readable: readable,
      feeds: feeds,
      live: live,
      newest_text: newestAll === null ? MISSING : (now === null ? MISSING : humanAge((now - newestAll) / 3600000)),
      newest_iso: newestAll === null ? "" : new Date(newestAll).toISOString().replace(/\.\d{3}Z$/, "Z"),
      classes: classes,
      research: researchVm,
      beats: beats,
      missed: beats.filter(function (b) { return !b.ok; }).length,
      latest: {date: text(latest.date), verdict: verdict, gaps: count(latest.gap_count),
        missing: Array.isArray(latest.missing_feeds) ? latest.missing_feeds.map(text) : [],
        notes: Array.isArray(latest.edge_notes) ? latest.edge_notes.map(text) : []},
      clock: {started: text(clock.started_utc), completes: text(clock.completes_utc),
        elapsed: isNumber(clock.elapsed_hours) ? clock.elapsed_hours : null,
        elapsed_text: isNumber(clock.elapsed_hours) ? num(clock.elapsed_hours, 1) + "h" : MISSING,
        accepted: clock.accepted === true, target: 72},
      incidents: incidents(files, nowIso),
      calibration: calibration(files.calibration),
      fillsim: fillsim(files.fillsim),
      safeguards: safeguards(files.safeguards),
      stamp: stampText("recorder + QC", corn),
      rstamp: recReadable ? stampText("recorder", rec) : stampText("recorder + QC", corn)
    };
  }

  // ----------------------------------------------------------- Testing

  function gateCells(verdict) {
    var byKey = {};
    if (verdict) { verdict.gates.forEach(function (g) { byKey[g.gate] = g.status; }); }
    return RULES.gate_order.map(function (k, i) {
      var st = verdict ? (byKey[k] || "unknown") : (k === "holdout" ? "not_run" : "unknown");
      var pres = RULES.gate_verdicts[st] || RULES.gate_verdicts.unknown;
      return {key: k, n: String(i + 1), name: RULES.gate_names[k], what: RULES.gate_short[k],
        plain: RULES.gate_plain[k], status: st, tone: pres.tone, label: pres.label};
    });
  }

  function testing(files) {
    var tr = tributes(files.tributes);
    var vd = verdictsModel(files.verdicts);
    var trl = envelope(files.trials, "trials");
    var known = (trl.state === "live" || trl.state === "empty");
    var n = known ? (isNumber(trl.data.global_n) ? trl.data.global_n : (trl.state === "empty" ? 0 : null)) : null;
    var byId = {};
    tr.cards.forEach(function (c) { byId[c.id] = c; });
    var judged = vd.list.map(function (v) {
      var c = byId[v.tribute_id] || {};
      return {id: v.tribute_id, name: humanName(c.name), family: text(c.family), district: text(c.district),
        status: text(c.status), outcome: v.outcome, gates: gateCells(v),
        raw_sharpe: v.raw_sharpe === null ? MISSING : num(v.raw_sharpe, 2),
        dsr: v.dsr === null ? MISSING : num(v.dsr, 2),
        n_at_judgment: v.n_trials === null ? MISSING : count(v.n_trials),
        holdout: v.holdout_status, blockers: v.blockers, judged: true};
    });
    var judgedIds = {};
    judged.forEach(function (j) { judgedIds[j.id] = true; });
    var pending = tr.cards.filter(function (c) { return !judgedIds[c.id]; }).map(function (c) {
      return {id: c.id, name: humanName(c.name), family: c.family, district: c.district, status: c.status,
        outcome: MISSING, gates: gateCells(null), raw_sharpe: MISSING, dsr: MISSING, n_at_judgment: MISSING,
        holdout: "not run", blockers: [], judged: false};
    });
    return {
      tributes: tr, verdicts: vd, trials: trl, dsr: dsr(files.dsr),
      n: n, n_text: n === null ? MISSING : count(n), n_state: trl.state,
      n_stamp: stampText("arena", trl),
      counter_of_record: text(trl.data.counter_of_record),
      gates: gateCells(null),
      judged: judged, pending: pending,
      tallies: [
        {label: "Judged", value: count(vd.list.length), live: vd.list.length > 0},
        {label: "Alive · drafts", value: count(tr.cards.length), live: tr.cards.length > 0},
        {label: "Graduated", value: count(vd.graduated.length), live: vd.graduated.length > 0},
        {label: "Killed", value: count(vd.killed.length), live: vd.killed.length > 0}
      ],
      next_trial: pending.length ? pending[0].id : MISSING,
      stamp: stampText("registry + arena", envelope(files.tributes, "tributes"))
    };
  }

  // --------------------------------------------------------- Graveyard

  function graveyard(files) {
    var tr = tributes(files.tributes);
    var vd = verdictsModel(files.verdicts);
    var reg = envelope(files.registry, "registry");
    var byId = {};
    tr.cards.forEach(function (c) { byId[c.id] = c; });
    var causeOf = function (v) {
      var hay = (v.blockers.join(" ") + " " + v.outcome).toLowerCase();
      var found = "other";
      RULES.death_causes.forEach(function (cz) { if (cz !== "other" && hay.indexOf(cz.toLowerCase()) !== -1) { found = cz; } });
      return found;
    };
    var stones = vd.killed.map(function (v) {
      var c = byId[v.tribute_id] || {};
      return {id: v.tribute_id, name: humanName(c.name), family: text(c.family), district: text(c.district),
        cause: causeOf(v), n: v.n_trials === null ? MISSING : count(v.n_trials), memo: v.blockers.join("; ") || MISSING};
    });
    var causes = ["All"].concat(RULES.death_causes).map(function (cz) {
      var n = cz === "All" ? stones.length : stones.filter(function (st) { return st.cause === cz; }).length;
      return {label: cz, count: count(n)};
    });
    var berths = vd.frozen.map(function (v) {
      var c = byId[v.tribute_id] || {};
      return {id: v.tribute_id, name: humanName(c.name), family: text(c.family), district: text(c.district), memo: v.blockers.join("; ") || MISSING};
    });
    var reserved = null;
    (Array.isArray(reg.data.hypotheses) ? reg.data.hypotheses : []).forEach(function (h) {
      var hh = isObject(h) ? h : {};
      if (/^H-?11$/i.test(String(hh.id || ""))) { reserved = {id: text(hh.id), title: text(hh.title), district: text(hh.district)}; }
    });
    return {
      verdicts: vd, stones: stones, causes: causes, berths: berths, reserved: reserved,
      counts: {grave: stones.length, cryo: berths.length},
      frames: RULES.empty_frames,
      stamp: stampText("kill wall", vd.env),
      cstamp: stampText("cryo", vd.env)
    };
  }

  // ----------------------------------------------------------- Trading

  function trading(files) {
    var tr = tributes(files.tributes);
    var env = envelope(files.tributes, "tributes");
    // The declared asset classes, from the same rules.js table the Data page
    // groups feeds by. "other" is the Data page's catch-all for something
    // unexpected turning up on the tape, not a class anything is traded in, so
    // it is not offered here. A declared class with no transactions still
    // appears — the rail describes the world, not today's rows.
    var assetClasses = RULES.asset_classes.filter(function (c) { return c.id !== "other"; });
    return {
      tributes: tr,
      drafts: tr.cards.length,
      sentence: RULES.phase4_sentence,
      books: [
        {key: "live", title: "Live", chip: "real money", pnl: "$0.00 unrealized", stamp: "broker · not connected · awaits arming", axis_mid: "$0.00"},
        {key: "paper", title: "Paper", chip: "paper", pnl: "$0.00 paper", stamp: "shadow book · awaits trial #1", axis_mid: "$0.00 paper"}
      ],
      attribution: [
        {label: "Gross alpha", note: "signal P&L before any cost"},
        {label: "Fees", note: "exchange + broker, per fill"},
        {label: "Slippage", note: "fill price vs decision price"},
        {label: "Funding", note: "carry and financing over the hold"},
        {label: "Net", note: "what actually reached the account", total: true}
      ],
      // District and asset class are NOT the same axis and must not read as
      // if they were. D3 happens to be prediction markets today and D1 crypto,
      // but a district is an organisational unit and an asset class is what is
      // being traded — the two compose, and either could change without the
      // other. So both groups stay, the district group keeps its codes, and
      // the class group carries full words plus a title that says which is
      // which (D-154).
      filters: [
        {key: "strategy", label: "Strategy", opts: ["All", "Drafts (" + count(tr.cards.length) + ")"]},
        {key: "district", label: "District", hint: "organisational unit — not the asset class",
         opts: ["All", "D1", "D2", "D3"]},
        // `vals` are the filter values the rows will be tagged with; they are
        // the class IDS from assetClassFor(), not the display labels, so a row
        // can be tagged straight from that function with no translation step
        // in between for the two to drift apart on.
        {key: "class", label: "Asset class", hint: "what is traded — not the district",
         opts: ["All"].concat(assetClasses.map(function (c) { return c.label; })),
         vals: [""].concat(assetClasses.map(function (c) { return c.id; })),
         // one entry per option, aligned by index, so the renderer can mark the
         // research class without re-deriving anything
         meta: [{}].concat(assetClasses.map(function (c) {
           return {tag: c.kind === "research" ? c.tag : "",
             tag_meaning: c.kind === "research" ? c.tag_meaning : ""};
         }))},
        {key: "book", label: "Book", opts: ["All", "Live", "Paper"]},
        {key: "range", label: "Range", opts: ["All time", "30d", "7d"]}
      ],
      limits: [{label: "Gross exposure"}, {label: "Per-name"}, {label: "Daily loss"}],
      states: [
        {label: "Staleness", note: "age of the newest mark vs the feed", value: "no feed yet", stamp: "recorder"},
        {label: "Kill switch", note: "halts all pods; set by the operator only", value: "disarmed · no pod", stamp: "risk engine"},
        {label: "Reconciliation", note: "broker positions vs our book", value: "nothing to reconcile", stamp: "broker"}
      ],
      stamp: stampText("village + bench", env)
    };
  }

  return {
    RULES: RULES,
    MISSING: MISSING,
    isNumber: isNumber,
    esc: esc,
    num: num,
    count: count,
    text: text,
    envelope: envelope,
    statusPresentation: statusPresentation,
    freshness: freshness,
    humanAge: humanAge,
    hash32: hash32,
    unit: unit,
    safeHref: safeHref,
    arenaMap: arenaMap,
    cockpit: cockpit,
    incidents: incidents,
    qcTile: qcTile,
    clockTile: clockTile,
    spendTile: spendTile,
    trialsTile: trialsTile,
    tributes: tributes,
    factors: factors,
    dsr: dsr,
    calibration: calibration,
    fillsim: fillsim,
    safeguards: safeguards,
    observatory: observatory,
    emptyFrame: emptyFrame,
    usd: usd,
    signedUsd: signedUsd,
    humanName: humanName,
    asOfText: asOfText,
    stampText: stampText,
    monthLabel: monthLabel,
    spendModel: spendModel,
    verdictsModel: verdictsModel,
    destinations: destinations,
    scoreboard: scoreboard,
    atlas: atlas,
    ledger: ledger,
    research: research,
    alerts: alerts,
    dataPage: dataPage,
    assetClassFor: assetClassFor,
    gateCells: gateCells,
    testing: testing,
    graveyard: graveyard,
    trading: trading
  };
});
