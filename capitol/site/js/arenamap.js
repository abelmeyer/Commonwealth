/* The Capitol — the Arena Map: deterministic radial layout + inline SVG.
 *
 * docs/visual-layer.md §"The Arena Map" is the binding spec, and the
 * operator's visual reference (2026-08-10, "Commonwealth System Map
 * Template") is the picture it describes: a dark starfield; a colorful
 * particle burst at the centre; ringed medallion anchors labelled in
 * wide-tracked serif caps OUTSIDE the ring; and each anchor sprouting a
 * branching constellation of dots joined by hairline edges — filled dots for
 * records, hollow for slots that do not exist yet, tone-coloured for the
 * last 24h. This file is that picture. Two properties matter more than it:
 *
 *   1. DETERMINISM. Layout is a pure function of arena_map.json. The same
 *      snapshot always draws the same constellation — positions come from an
 *      FNV-1a hash of stable seed strings, never from Math.random and never
 *      from the clock. tests/capitol_site/test_arena_map.py pins this.
 *   2. HONESTY. hollow = a record slot that does not exist yet (its milestone
 *      is the dot's tooltip and the zone's caption), filled = a real record,
 *      accent = touched in the last 24h. A zone with nothing in it is drawn
 *      AWAITING with its milestone — never hidden, never faked.
 *
 * No chart library, no canvas, no external anything: one <svg> element built
 * as a string.
 */
(function (root, factory) {
  var vm = (typeof require !== "undefined" && typeof module !== "undefined")
    ? require("./viewmodel.js")
    : root.CapitolVM;
  var api = factory(vm);
  if (typeof module !== "undefined" && module.exports) { module.exports = api; }
  root.CapitolMap = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (VM) {
  "use strict";

  var W = 1280;
  var H = 1080;
  var CX = 640;
  var CY = 540;
  var RING = 330;          // radius of the zone anchors
  var BURST = 138;         // outer radius of the Cornucopia particle burst
  var LABEL_R = 508;       // labels sit OUTSIDE the ring, beyond the trees
  var TREE_MAX = RING + 98;  // no chain may reach the label band
  var MOTE_CAP = 420;      // drawn motes; the true count is always printed
  var DOT_CAP = 36;        // drawn dots per zone; overflow is stated in words
  var ARMS = 6;            // branches per constellation
  var STARS = 110;         // background starfield points
  var GOLDEN = 2.399963229728653; // radians — the sunflower angle

  //: The burst's confetti. Drawn from the site's own tone palette so every
  //: hue on this page is one the design system already speaks; assignment is
  //: hashed per mote, so a mote keeps its colour for life.
  var MOTE_HUES = ["#e2635f", "#57c98a", "#d9b46a", "#a97ee0", "#e08a4c", "#6a9fd9"];

  function round(n) { return Math.round(n * 100) / 100; }
  function clamp(n, lo, hi) { return Math.min(hi, Math.max(lo, n)); }

  /** The starfield: fixed faint points over the whole canvas, seeded. */
  function starPositions() {
    var out = [];
    for (var i = 0; i < STARS; i++) {
      out.push({
        x: round(VM.unit("star-x:" + i) * W),
        y: round(VM.unit("star-y:" + i) * H),
        r: round(0.6 + VM.unit("star-r:" + i) * 1.0),
        o: round(0.06 + VM.unit("star-o:" + i) * 0.22)
      });
    }
    return out;
  }

  /**
   * The Cornucopia burst: a phyllotaxis spiral, so N motes always land in the
   * same places and adding one mote never reshuffles the others. Each mote
   * carries a hashed hue; roughly one in six also gets a hairline ray back to
   * the core, which is what makes the centre read as a burst and not a blob.
   */
  function motePositions(n) {
    var drawn = Math.min(n, MOTE_CAP);
    var out = [];
    for (var i = 0; i < drawn; i++) {
      var frac = (i + 0.5) / MOTE_CAP;
      var r = BURST * Math.sqrt(frac);
      var a = i * GOLDEN + VM.unit("mote-angle:" + i) * 0.22;
      var jitter = 1 + (VM.unit("mote-radius:" + i) - 0.5) * 0.16;
      out.push({
        x: round(CX + Math.cos(a) * r * jitter),
        y: round(CY + Math.sin(a) * r * jitter),
        r: round(1.1 + VM.unit("mote-size:" + i) * 1.7),
        o: round(0.35 + VM.unit("mote-alpha:" + i) * 0.55),
        hue: MOTE_HUES[Math.floor(VM.unit("mote-hue:" + i) * MOTE_HUES.length) % MOTE_HUES.length],
        ray: VM.unit("mote-ray:" + i) < 0.17
      });
    }
    return {drawn: out, overflow: Math.max(0, n - drawn)};
  }

  /**
   * A zone's constellation: ARMS chains random-walking outward from the
   * anchor, each step's drift hashed from the zone id + arm + step — so the
   * tree is pure structure-from-seed, dot #7 is always in the same place for
   * a given zone, and APPENDING a dot never moves the ones already drawn.
   * Steps shorten as the chain grows, which keeps every tree inside the label
   * radius; edges join each dot to its parent, which is what turns a scatter
   * of dots into a constellation.
   */
  function dotPositions(zone, angle, ax, ay) {
    var drawn = zone.dots.slice(0, DOT_CAP);
    // Per-arm walk cursors, all starting at the medallion's rim.
    var arms = [];
    for (var k = 0; k < ARMS; k++) {
      var fan = (k - (ARMS - 1) / 2) * 0.115;
      var a0 = angle + fan + (VM.unit("arm:" + zone.id + ":" + k) - 0.5) * 0.08;
      arms.push({
        x: ax + Math.cos(a0) * 24,
        y: ay + Math.sin(a0) * 24,
        a: a0
      });
    }
    var out = drawn.map(function (d, j) {
      var arm = arms[j % ARMS];
      var step = Math.floor(j / ARMS);
      // Drift: the chain wanders but is pulled back toward its own base
      // bearing, so it meanders without invading the neighbouring sector.
      var drift = (VM.unit("drift:" + zone.id + ":" + (j % ARMS) + ":" + step) - 0.5) * 0.62;
      arm.a = arm.a * 0.82 + (angle + ((j % ARMS) - (ARMS - 1) / 2) * 0.115) * 0.18 + drift;
      var len = Math.max(15, 30 - step * 2.5) * (0.85 + VM.unit("len:" + d.seed) * 0.3);
      var px = arm.x;
      var py = arm.y;
      arm.x += Math.cos(arm.a) * len;
      arm.y += Math.sin(arm.a) * len;
      // The label band is protected ground: a chain that would cross it is
      // folded back onto the rim, so long constellations curl sideways (as
      // the reference's do) instead of running through their own name.
      var rr = Math.hypot(arm.x - CX, arm.y - CY);
      if (rr > TREE_MAX) {
        arm.x = CX + (arm.x - CX) * TREE_MAX / rr;
        arm.y = CY + (arm.y - CY) * TREE_MAX / rr;
      }
      return {
        x: round(arm.x),
        y: round(arm.y),
        px: round(px),
        py: round(py),
        r: d.kind === "accent" ? 4.0 : (d.kind === "filled" ? 4.4 : 3.4),
        kind: d.kind,
        label: d.label,
        milestone: d.milestone,
        href: d.href
      };
    });
    return {drawn: out, overflow: Math.max(0, zone.dots.length - drawn.length)};
  }

  /**
   * Pure geometry. Returns plain numbers only — no markup — so a test can
   * assert determinism and containment without parsing SVG.
   */
  function layout(mapVM) {
    var zones = mapVM.zones;
    var n = zones.length;
    var placed = zones.map(function (z, i) {
      // First zone at 12 o'clock, then clockwise. Fixed template: the ring
      // depends only on how many zones the snapshot carries.
      var angle = (-Math.PI / 2) + (n === 0 ? 0 : (i * 2 * Math.PI / n));
      var ax = CX + Math.cos(angle) * RING;
      var ay = CY + Math.sin(angle) * RING;
      // Labels sit OUTSIDE the ring (the reference's serif caps at the map's
      // edge), beyond the constellation, clamped so long names never leave
      // the canvas. Centred text with a clamp keeps every sector's label
      // horizontal and clear of its own tree.
      var lx = clamp(CX + Math.cos(angle) * LABEL_R, 150, W - 150);
      var ly = clamp(CY + Math.sin(angle) * LABEL_R, 64, H - 46);
      return {
        id: z.id,
        angle: round(angle),
        ax: round(ax),
        ay: round(ay),
        label_x: round(lx),
        label_y: round(ly),
        text_anchor: "middle",
        dots: dotPositions(z, angle, ax, ay),
        zone: z
      };
    });
    return {
      width: W,
      height: H,
      cx: CX,
      cy: CY,
      ring: RING,
      burst: BURST,
      label_radius: LABEL_R,
      stars: starPositions(),
      motes: motePositions(mapVM.center.motes === null ? 0 : mapVM.center.motes),
      zones: placed
    };
  }

  // -------------------------------------------------------------- rendering

  function esc(v) { return VM.esc(v); }

  function dotTitle(d) {
    var bits = [];
    if (d.label !== VM.MISSING) { bits.push(d.label); }
    bits.push(VM.RULES.dots[d.kind].plain);
    if (d.milestone !== VM.MISSING) { bits.push("milestone: " + d.milestone); }
    return bits.join(" — ");
  }

  function zoneMarkup(p) {
    var z = p.zone;
    var parts = [];
    parts.push('<g class="zone zone--' + esc(z.tone) + '" data-zone="' + esc(z.id) + '">');
    // The spur from the centre outward: dotted, faint — the constellation is
    // attached to the Cornucopia, because every record here descends from the
    // recorded tape.
    parts.push('<line class="spur" x1="' + round(CX + Math.cos(p.angle) * (BURST + 16))
      + '" y1="' + round(CY + Math.sin(p.angle) * (BURST + 16))
      + '" x2="' + round(CX + Math.cos(p.angle) * (RING - 26))
      + '" y2="' + round(CY + Math.sin(p.angle) * (RING - 26)) + '"/>');
    // Edges under dots: each dot back to its parent; the first step of every
    // arm leaves from the medallion's rim.
    p.dots.drawn.forEach(function (d) {
      parts.push('<line class="edge" x1="' + d.px + '" y1="' + d.py
        + '" x2="' + d.x + '" y2="' + d.y + '"/>');
    });
    // The anchor as a medallion: a faint outer halo, a ringed disc in the
    // zone's tone, and the zone's serif initial as its glyph.
    parts.push('<circle class="anchor-halo" cx="' + p.ax + '" cy="' + p.ay + '" r="24"/>');
    parts.push('<circle class="anchor" cx="' + p.ax + '" cy="' + p.ay + '" r="18"/>');
    parts.push('<text class="anchor-glyph" x="' + p.ax + '" y="' + round(p.ay + 5.5)
      + '" text-anchor="middle">' + esc((z.label || "?").charAt(0)) + "</text>");
    p.dots.drawn.forEach(function (d) {
      parts.push('<circle class="dot dot--' + esc(d.kind) + '" cx="' + d.x + '" cy="' + d.y
        + '" r="' + d.r + '"><title>' + esc(dotTitle(d)) + '</title></circle>');
    });
    parts.push('<text class="zone-label" x="' + p.label_x + '" y="' + p.label_y
      + '" text-anchor="' + esc(p.text_anchor) + '">' + esc(z.label) + '</text>');
    parts.push('<text class="zone-sub" x="' + p.label_x + '" y="' + round(p.label_y + 20)
      + '" text-anchor="' + esc(p.text_anchor) + '">' + esc(z.sublabel) + '</text>');
    parts.push('<text class="zone-state" x="' + p.label_x + '" y="' + round(p.label_y + 37)
      + '" text-anchor="' + esc(p.text_anchor) + '">' + esc(z.state_label) + '</text>');
    parts.push("</g>");
    var inner = parts.join("");
    var caption = z.label + " — " + z.sublabel + ". " + z.state_label + ". "
      + (z.state === "live"
        ? (z.counts.filled + " records, " + z.counts.hollow + " slots still empty.")
        : ("Milestone: " + z.milestone));
    if (z.href) {
      return '<a class="zone-link" href="' + esc(z.href) + '" aria-label="' + esc(caption) + '">'
        + inner + "</a>";
    }
    return '<g class="zone-link zone-link--dead" aria-label="' + esc(caption) + '">' + inner + "</g>";
  }

  function centerMarkup(mapVM, lay) {
    var c = mapVM.center;
    var parts = [];
    parts.push('<g class="cornucopia" data-state="' + esc(c.state) + '">');
    // Rays first, so every mote draws over its own hairline.
    lay.motes.drawn.forEach(function (m) {
      if (m.ray) {
        parts.push('<line class="burst-ray" x1="' + CX + '" y1="' + CY
          + '" x2="' + m.x + '" y2="' + m.y + '"/>');
      }
    });
    lay.motes.drawn.forEach(function (m) {
      parts.push('<circle class="mote" cx="' + m.x + '" cy="' + m.y + '" r="' + m.r
        + '" fill="' + esc(m.hue) + '" opacity="' + m.o + '"/>');
    });
    if (lay.motes.drawn.length === 0) {
      parts.push('<circle class="burst-void" cx="' + CX + '" cy="' + CY + '" r="46"/>');
    }
    parts.push('<text class="center-label" x="' + CX + '" y="' + (CY - 8)
      + '" text-anchor="middle">' + esc(c.label) + "</text>");
    parts.push('<text class="center-sub" x="' + CX + '" y="' + (CY + 12)
      + '" text-anchor="middle">' + esc(c.sublabel) + "</text>");
    parts.push('<text class="center-count" x="' + CX + '" y="' + (CY + 34)
      + '" text-anchor="middle">' + esc(c.motes_text) + " motes</text>");
    parts.push("</g>");
    return parts.join("");
  }

  /** The whole map as one inline <svg> string. */
  function svg(mapVM) {
    var lay = layout(mapVM);
    var body = [
      '<svg class="arena-map" viewBox="0 0 ' + W + " " + H + '" role="img" '
        + 'aria-labelledby="arena-map-title arena-map-desc" preserveAspectRatio="xMidYMid meet">',
      '<title id="arena-map-title">The Arena Map</title>',
      '<desc id="arena-map-desc">A radial map of the season. The Cornucopia burst at the centre is '
        + 'the recorded tape; each constellation in the ring is one organ of the platform. Filled '
        + 'dots are real records, hollow dots are record slots that do not exist yet, accent dots '
        + 'were touched in the last 24 hours. The same list below is a plain, keyboard-navigable '
        + 'copy of this picture.</desc>'
    ];
    lay.stars.forEach(function (s) {
      body.push('<circle class="star" cx="' + s.x + '" cy="' + s.y + '" r="' + s.r
        + '" opacity="' + s.o + '"/>');
    });
    body.push(centerMarkup(mapVM, lay));
    lay.zones.forEach(function (p) { body.push(zoneMarkup(p)); });
    body.push("</svg>");
    return body.join("");
  }

  /**
   * The map's text twin. Phones, screen readers and "I want to read it"
   * all get the same facts — including every zone's milestone sentence, which
   * is what makes the empty map legible rather than merely pretty.
   */
  function legendHtml(mapVM) {
    var rows = mapVM.zones.map(function (z) {
      var head = z.href
        ? '<a href="' + esc(z.href) + '">' + esc(z.label) + "</a>"
        : "<span>" + esc(z.label) + "</span>"
          + (z.page_pending
            ? ' <span class="pending">(' + esc(VM.RULES.no_page_yet) + ")</span>"
            : "");
      var overflow = z.dots.length > DOT_CAP
        ? '<span class="overflow">' + (z.dots.length - DOT_CAP)
          + " further dots exist and are not drawn on the map</span>"
        : "";
      var body = z.state === "live"
        ? '<span class="zone-counts">' + z.counts.filled + " filled · " + z.counts.hollow
          + " hollow · " + z.counts.accent + " touched in 24h</span>" + overflow
        : '<span class="milestone">Milestone: ' + esc(z.milestone) + "</span>" + overflow;
      return '<li class="zone-row zone-row--' + esc(z.tone) + '">'
        + '<span class="zone-row-head">' + head
        + ' <span class="chip chip--' + esc(z.tone) + '">' + esc(z.state_label) + "</span></span>"
        + '<span class="zone-row-sub">' + esc(z.sublabel) + "</span>"
        + body + "</li>";
    });
    return '<ul class="zone-list">' + rows.join("") + "</ul>";
  }

  return {
    W: W, H: H, CX: CX, CY: CY, RING: RING, BURST: BURST,
    LABEL_R: LABEL_R, MOTE_CAP: MOTE_CAP, DOT_CAP: DOT_CAP,
    layout: layout,
    svg: svg,
    legendHtml: legendHtml
  };
});
