/* Drive boot.js's refresh rules over a minimal DOM and print the result as
 * JSON on stdout.
 *
 *   node tests/capitol_site/refresh_harness.js
 *
 * Why a hand-built DOM. The rules under test — what is captured, what is put
 * back, when a tick is skipped — are decisions about elements, and the suite
 * has no browser (the layout screen has one, but it is a separate, optional
 * job). So the shapes render.js actually emits are rebuilt here as data, and
 * `test_refresh.py` asserts *against the real rendered HTML* that these shapes
 * are still the ones the site ships. If a renderer changes its markup, that
 * guard fails and this harness is wrong rather than quietly passing.
 *
 * The refresh is modelled honestly: `build()` is called twice, exactly as a
 * re-render calls pageMarkup() twice, and the second tree has never seen the
 * reader. Nothing is carried over except the captured state.
 */
"use strict";

const path = require("path");

const SITE = path.resolve(__dirname, "..", "..", "capitol", "site", "js");

// boot.js reads a couple of browser globals when it restores; give it the two
// it is allowed to see, so the scroll rule is exercised rather than skipped.
const scrolled = {x: null, y: null};
global.window = {
  scrollX: 40,
  scrollY: 120,
  scrollTo: function (x, y) { scrolled.x = x; scrolled.y = y; }
};

require(path.join(SITE, "viewmodel.js"));
require(path.join(SITE, "render.js"));
const BOOT = require(path.join(SITE, "boot.js"));

// ----------------------------------------------------------------- the DOM

function El(tag, attrs, kids) {
  this.tagName = tag.toUpperCase();
  this.nodeType = 1;
  this.parentNode = null;
  this.children = [];
  this._attrs = {};
  this._text = "";
  this.value = "";
  this.scrollTop = 0;
  this.focused = false;
  this.style = {};
  this.ownerDocument = doc;
  Object.keys(attrs || {}).forEach(function (name) {
    this._attrs[name] = String(attrs[name]);
  }, this);
  (kids || []).forEach(function (kid) { this.appendChild(kid); }, this);
}

El.prototype.getAttribute = function (name) {
  return Object.prototype.hasOwnProperty.call(this._attrs, name) ? this._attrs[name] : null;
};
El.prototype.setAttribute = function (name, value) { this._attrs[name] = String(value); };
El.prototype.appendChild = function (kid) {
  kid.parentNode = this;
  this.children.push(kid);
  return kid;
};
El.prototype.focus = function () { doc.activeElement = this; };

// `hidden` reflects the attribute, the way the real property does: that is
// what boot.js toggles and what `[hidden]` in the markup means.
Object.defineProperty(El.prototype, "hidden", {
  get: function () { return Object.prototype.hasOwnProperty.call(this._attrs, "hidden"); },
  set: function (on) {
    if (on) { this._attrs.hidden = ""; } else { delete this._attrs.hidden; }
  }
});

Object.defineProperty(El.prototype, "className", {
  get: function () { return this.getAttribute("class") || ""; },
  set: function (value) { this.setAttribute("class", value); }
});

Object.defineProperty(El.prototype, "textContent", {
  get: function () {
    if (!this.children.length) { return this._text; }
    return this.children.map(function (k) { return k.textContent; }).join("");
  },
  set: function (value) { this.children = []; this._text = String(value); }
});

const doc = {
  activeElement: null,
  hidden: false,
  createElement: function (tag) { return new El(tag, {}, []); },
  getElementById: function (id) { return find(doc.root, function (el) { return el.getAttribute("id") === id; }); }
};

function find(root, pred) {
  if (!root) { return null; }
  if (pred(root)) { return root; }
  for (let i = 0; i < root.children.length; i++) {
    const hit = find(root.children[i], pred);
    if (hit) { return hit; }
  }
  return null;
}

function byId(root, id) {
  return find(root, function (el) { return el.getAttribute("id") === id; });
}

function byClass(root, cls) {
  return find(root, function (el) {
    return (" " + (el.getAttribute("class") || "") + " ").indexOf(" " + cls + " ") !== -1;
  });
}

// ------------------------------------------------- the shapes render.js emits

/** A freshly rendered page: no reader has touched it. */
function build() {
  return new El("main", {id: "app"}, [
    // a disclosure. The Data page's asset-class bar (D-149) is the shape that
    // matters: its body is a `.ac-body`, NOT a `.row-body`, so anything that
    // restores by class name alone silently stops opening it. What makes it
    // restorable is the aria-controls/id pair, which every disclosure has.
    new El("div", {class: "sb-row"}, [
      new El("button", {class: "row-expand", type: "button",
        "aria-expanded": "false", "aria-controls": "ac-crypto"}, []),
      new El("div", {class: "ac-body", id: "ac-crypto", hidden: ""}, [])
    ]),
    // a filter group
    new El("div", {class: "filters", "data-list": "book-rows"}, [
      new El("button", {class: "filter", "data-key": "all", "data-val": "",
        "aria-pressed": "true"}, []),
      new El("button", {class: "filter", "data-key": "book", "data-val": "paper",
        "aria-pressed": "false"}, [])
    ]),
    // the Graveyard's tabs
    new El("div", {class: "tabs", role: "tablist"}, [
      new El("button", {class: "tab", role: "tab", "aria-selected": "true",
        "aria-controls": "graveyard-panel", "data-tab": "graveyard"}, []),
      new El("button", {class: "tab", role: "tab", "aria-selected": "false",
        "aria-controls": "cryochamber", "data-tab": "cryochamber"}, [])
    ]),
    new El("section", {class: "tabpanel", id: "graveyard-panel", "data-tab": "graveyard"}, []),
    new El("section", {class: "tabpanel", id: "cryochamber", "data-tab": "cryochamber",
      hidden: ""}, []),
    // the Quantbot
    new El("div", {class: "qb", id: "qb"}, [
      new El("section", {class: "qb-panel", id: "qb-panel", hidden: ""}, [
        new El("div", {class: "qb-log", id: "qb-log"}, []),
        new El("form", {class: "qb-in", "data-log": "qb-log"}, [
          new El("input", {id: "qb-input", type: "text"}, [])
        ])
      ]),
      new El("button", {class: "qb-pill", id: "qb-pill", "aria-expanded": "false"}, [])
    ]),
    // the phone sheet and the Atlas breakdown
    new El("div", {class: "scrim", id: "sheet-scrim", hidden: ""}, []),
    new El("section", {class: "sheet", id: "sheet", hidden: "", "data-sheet": "",
      "aria-label": "Scoreboard"}, [
      new El("span", {class: "sheet-title", id: "sheet-title"}, []),
      new El("div", {class: "sheet-body", "data-sheet": "score"}, []),
      new El("div", {class: "sheet-body", "data-sheet": "break", hidden: ""}, [])
    ]),
    new El("div", {class: "brk", id: "brk", hidden: ""}, []),
    new El("button", {class: "dial-open", "aria-expanded": "false",
      "aria-controls": "brk", "aria-label": "Where the money is"}, [])
  ]);
}

/** What the reader did: open a row, switch tab, filter, chat, open the sheet. */
function useThePage(root) {
  const expand = byClass(root, "row-expand");
  expand.setAttribute("aria-expanded", "true");
  byId(root, "ac-crypto").hidden = false;
  byClass(root, "sb-row").setAttribute("class", "sb-row open");

  root.children[1].children[0].setAttribute("aria-pressed", "false");
  root.children[1].children[1].setAttribute("aria-pressed", "true");

  const tabs = byClass(root, "tabs");
  tabs.children[0].setAttribute("aria-selected", "false");
  tabs.children[1].setAttribute("aria-selected", "true");
  byId(root, "graveyard-panel").hidden = true;
  byId(root, "cryochamber").hidden = false;

  byId(root, "qb-panel").hidden = false;
  byId(root, "qb-pill").setAttribute("aria-expanded", "true");
  const log = byId(root, "qb-log");
  const you = new El("div", {class: "msg msg--you"}, []);
  you.textContent = "who is trading?";
  const bot = new El("div", {class: "msg msg--bot"}, []);
  bot.textContent = "Not connected.";
  log.appendChild(you);
  log.appendChild(bot);
  log.scrollTop = 88;
  byId(root, "qb-input").value = "half a question";

  byId(root, "sheet").hidden = false;
  byId(root, "sheet").setAttribute("data-sheet", "break");
  byId(root, "sheet").setAttribute("aria-label", "Where the money is");
  byId(root, "sheet-title").textContent = "Where the money is";
  byId(root, "sheet-scrim").hidden = false;
  byId(root, "brk").hidden = false;
  byClass(root, "dial-open").setAttribute("aria-expanded", "true");
  byClass(root, "dial-open").textContent = "▴";
}

/** Everything a test wants to know about one tree, as plain data. */
function readback(root) {
  const tabs = byClass(root, "tabs");
  const log = byId(root, "qb-log");
  return {
    row_expanded: byClass(root, "row-expand").getAttribute("aria-expanded"),
    row_body_hidden: byId(root, "ac-crypto").hidden,
    row_class: byClass(root, "sb-row").getAttribute("class"),
    filter_all: root.children[1].children[0].getAttribute("aria-pressed"),
    filter_paper: root.children[1].children[1].getAttribute("aria-pressed"),
    tab_graveyard: tabs.children[0].getAttribute("aria-selected"),
    tab_cryo: tabs.children[1].getAttribute("aria-selected"),
    panel_graveyard_hidden: byId(root, "graveyard-panel").hidden,
    panel_cryo_hidden: byId(root, "cryochamber").hidden,
    qb_panel_hidden: byId(root, "qb-panel").hidden,
    qb_pill_expanded: byId(root, "qb-pill").getAttribute("aria-expanded"),
    qb_log: log.children.map(function (m) {
      return {cls: m.getAttribute("class"), text: m.textContent};
    }),
    qb_log_scroll: log.scrollTop,
    qb_input: byId(root, "qb-input").value,
    sheet_hidden: byId(root, "sheet").hidden,
    sheet_kind: byId(root, "sheet").getAttribute("data-sheet"),
    sheet_label: byId(root, "sheet").getAttribute("aria-label"),
    sheet_title: byId(root, "sheet-title").textContent,
    scrim_hidden: byId(root, "sheet-scrim").hidden,
    brk_hidden: byId(root, "brk").hidden,
    dial_expanded: byClass(root, "dial-open").getAttribute("aria-expanded"),
    dial_text: byClass(root, "dial-open").textContent
  };
}

// ------------------------------------------------------------------- cases

const out = {refresh_ms: BOOT.REFRESH_MS, live_id: BOOT.LIVE_ID};

// 1. a refresh across which the reader keeps their place
const used = build();
doc.root = used;
useThePage(used);
out.before = readback(used);
const state = BOOT.captureState(used, doc);
out.unkeyed = state.unkeyed;
out.captured_scroll = {x: state.scrollX, y: state.scrollY};

const rendered = build();          // the re-render: a clean tree
doc.root = rendered;
out.fresh = readback(rendered);    // proof the new tree really is untouched
BOOT.restoreState(rendered, state, doc);
out.after = readback(rendered);
out.scrolled_to = {x: scrolled.x, y: scrolled.y};

// 2. focus is put back on the element that had it
const focusTree = build();
doc.root = focusTree;
byId(focusTree, "qb-input").focus();
const focusState = BOOT.captureState(focusTree, doc);
const focusRendered = build();
doc.root = focusRendered;
doc.activeElement = null;
BOOT.restoreState(focusRendered, focusState, doc);
out.focus_restored = doc.activeElement === byId(focusRendered, "qb-input");

// 3. the skip rules
doc.root = build();
doc.activeElement = null;
doc.hidden = false;
const quiet = doc.root;
out.blocked = {
  quiet: BOOT.refreshBlockedBy(doc, false, quiet),
  hidden_tab: (function () {
    doc.hidden = true;
    const why = BOOT.refreshBlockedBy(doc, false, quiet);
    doc.hidden = false;
    return why;
  }()),
  pointer_down: BOOT.refreshBlockedBy(doc, true, quiet),
  focus_in_input: (function () {
    doc.activeElement = byId(quiet, "qb-input");
    const why = BOOT.refreshBlockedBy(doc, false, quiet);
    doc.activeElement = null;
    return why;
  }()),
  focus_in_button: (function () {
    doc.activeElement = byId(quiet, "qb-pill");
    const why = BOOT.refreshBlockedBy(doc, false, quiet);
    doc.activeElement = null;
    return why;
  }()),
  focus_inside_a_button: (function () {
    const label = new El("span", {}, []);
    byId(quiet, "qb-pill").appendChild(label);
    doc.activeElement = label;
    const why = BOOT.refreshBlockedBy(doc, false, quiet);
    doc.activeElement = null;
    return why;
  }()),
  focus_on_a_link: (function () {
    const link = new El("a", {href: "index.html"}, []);
    quiet.appendChild(link);
    doc.activeElement = link;
    const why = BOOT.refreshBlockedBy(doc, false, quiet);
    doc.activeElement = null;
    return why;
  }())
};

// 4. an open disclosure that carries no key at all: it cannot be put back, so
//    the tick must not happen while it is open
const unkeyable = build();
doc.root = unkeyable;
const orphan = new El("div", {class: "row-body"}, []);   // no id, nothing to key on
unkeyable.appendChild(orphan);
out.blocked.unkeyable_open = BOOT.refreshBlockedBy(doc, false, unkeyable);
orphan.hidden = true;
out.blocked.unkeyable_closed = BOOT.refreshBlockedBy(doc, false, unkeyable);

// 5. what counts as a failed tick
const good = {meta: {a: 1}, spend: {b: 2}};
out.tick_failed = {
  all_good: BOOT.tickFailed(good, {meta: {a: 1}, spend: {b: 2}}, ["meta", "spend"]),
  one_stopped_parsing: BOOT.tickFailed(good, {meta: {a: 1}, spend: null}, ["meta", "spend"]),
  everything_gone: BOOT.tickFailed(good, {meta: null, spend: null}, ["meta", "spend"]),
  absent_all_along: BOOT.tickFailed({meta: {a: 1}, spend: null},
    {meta: {a: 1}, spend: null}, ["meta", "spend"]),
  no_answer_at_all: BOOT.tickFailed(good, null, ["meta", "spend"]),
  first_load: BOOT.tickFailed(null, {meta: {a: 1}, spend: null}, ["meta", "spend"])
};

// 6. a refresh is a silent swap: the arrival animations must not replay
const staged = new El("main", {id: "app"}, [
  new El("div", {class: "atlas", id: "atlas"}, [
    new El("div", {class: "atlas-stage atlas-stage--desktop", id: "stage-d"}, [
      new El("a", {class: "dest dest--lit", "data-dest": "trading"}, [])
    ])
  ]),
  new El("section", {class: "qb-panel", id: "qb-panel", hidden: ""}, []),
  new El("section", {class: "sheet", id: "sheet"}, []),
  new El("div", {class: "ring-glow"}, [])
]);
BOOT.quietEntrances(staged);
out.silent_swap = {
  atlas: byClass(staged, "atlas").style.animation || "",
  stage: byId(staged, "stage-d").style.animation || "",
  door: byClass(staged, "dest").style.animation || "",
  open_sheet: byId(staged, "sheet").style.animation || "",
  closed_panel: byId(staged, "qb-panel").style.animation || "",
  decorative_loop: byClass(staged, "ring-glow").style.animation || ""
};

// 7. what the live indicator says
out.live_text = {
  just_updated: BOOT.liveText({mode: "ok", ageSeconds: 1}),
  updated: BOOT.liveText({mode: "ok", ageSeconds: 12}),
  minutes: BOOT.liveText({mode: "ok", ageSeconds: 125}),
  failed: BOOT.liveText({mode: "failed"}),
  paused: BOOT.liveText({mode: "paused"})
};

process.stdout.write(JSON.stringify(out));
