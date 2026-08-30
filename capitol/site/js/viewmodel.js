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
    calibration: calibration,
    fillsim: fillsim,
    safeguards: safeguards,
    emptyFrame: emptyFrame
  };
});
