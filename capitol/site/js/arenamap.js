/* The Capitol — the Arena Map: deterministic radial layout + inline SVG.
 *
 * docs/visual-layer.md §"The Arena Map" is the binding spec. Two properties
 * matter more than the picture:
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

  var W = 1000;
  var H = 1000;
  var CX = 500;
  var CY = 500;
  var RING = 322;          // radius of the zone anchors
  var BURST = 150;         // outer radius of the Cornucopia particle burst
  var MOTE_CAP = 420;      // drawn motes; the true count is always printed
  var DOT_CAP = 48;        // drawn dots per zone; overflow is stated in words
  var GOLDEN = 2.399963229728653; // radians — the sunflower angle

  function round(n) { return Math.round(n * 100) / 100; }

  /**
   * The Cornucopia burst: a phyllotaxis spiral, so N motes always land in the
   * same places and adding one mote never reshuffles the others.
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
        o: round(0.35 + VM.unit("mote-alpha:" + i) * 0.55)
      });
    }
    return {drawn: out, overflow: Math.max(0, n - drawn)};
  }

  /**
   * A zone's constellation: three arms sprouting outward from the anchor,
   * filled in a fixed order so dot #7 is always in the same place for a given
   * zone id.
   */
  var ARMS = 5;

  function dotPositions(zone, angle, ax, ay) {
    var drawn = zone.dots.slice(0, DOT_CAP);
    var out = drawn.map(function (d, j) {
      var arm = j % ARMS;
      var step = Math.floor(j / ARMS);
      var spread = (arm - (ARMS - 1) / 2) * 0.17;
      var a = angle + spread + (VM.unit("a:" + d.seed) - 0.5) * 0.10;
      var r = 20 + step * 11 + (VM.unit("r:" + d.seed) - 0.5) * 6;
      return {
        x: round(ax + Math.cos(a) * r),
        y: round(ay + Math.sin(a) * r),
        r: d.kind === "accent" ? 4.2 : (d.kind === "filled" ? 3.6 : 3.2),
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
      var cosA = Math.cos(angle);
      // Labels sit INSIDE the ring and read toward the centre, so a zone's
      // own constellation — which grows outward from the anchor — never
      // overprints its own name.
      var anchorSide = cosA > 0.2 ? "end" : (cosA < -0.2 ? "start" : "middle");
      var labelR = RING - 40;
      return {
        id: z.id,
        angle: round(angle),
        ax: round(ax),
        ay: round(ay),
        label_x: round(CX + Math.cos(angle) * labelR),
        label_y: round(CY + Math.sin(angle) * labelR),
        text_anchor: anchorSide,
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
    // The spur from the centre outward: the constellation is attached to the
    // Cornucopia, because every record here descends from the recorded tape.
    parts.push('<line class="spur" x1="' + round(CX + Math.cos(p.angle) * (BURST + 18))
      + '" y1="' + round(CY + Math.sin(p.angle) * (BURST + 18))
      + '" x2="' + p.ax + '" y2="' + p.ay + '"/>');
    parts.push('<circle class="anchor" cx="' + p.ax + '" cy="' + p.ay + '" r="7"/>');
    p.dots.drawn.forEach(function (d) {
      parts.push('<circle class="dot dot--' + esc(d.kind) + '" cx="' + d.x + '" cy="' + d.y
        + '" r="' + d.r + '"><title>' + esc(dotTitle(d)) + '</title></circle>');
    });
    // A zone at the top or the bottom of the ring has its anchor directly
    // above or below its label; nudge the text block clear of it.
    var dy = p.text_anchor === "middle" ? (p.label_y < CY ? 12 : -34) : 0;
    parts.push('<text class="zone-label" x="' + p.label_x + '" y="' + round(p.label_y + dy)
      + '" text-anchor="' + esc(p.text_anchor) + '">' + esc(z.label) + '</text>');
    parts.push('<text class="zone-sub" x="' + p.label_x + '" y="' + round(p.label_y + dy + 17)
      + '" text-anchor="' + esc(p.text_anchor) + '">' + esc(z.sublabel) + '</text>');
    parts.push('<text class="zone-state" x="' + p.label_x + '" y="' + round(p.label_y + dy + 33)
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
    parts.push('<circle class="burst-halo" cx="' + CX + '" cy="' + CY + '" r="' + (BURST + 8) + '"/>');
    lay.motes.drawn.forEach(function (m) {
      parts.push('<circle class="mote" cx="' + m.x + '" cy="' + m.y + '" r="' + m.r
        + '" opacity="' + m.o + '"/>');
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
        + 'copy of this picture.</desc>',
      '<circle class="ring-guide" cx="' + CX + '" cy="' + CY + '" r="' + RING + '"/>',
      centerMarkup(mapVM, lay)
    ];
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
    MOTE_CAP: MOTE_CAP, DOT_CAP: DOT_CAP,
    layout: layout,
    svg: svg,
    legendHtml: legendHtml
  };
});
