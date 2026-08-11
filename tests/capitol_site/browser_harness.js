/* Load the site the way a BROWSER loads it: five classic <script> tags, in the
 * order the HTML lists them, in a context with no `require` and no `module` —
 * only globals.
 *
 * The CommonJS path (harness.js) exercises the same functions, so a module
 * that works there could still leave the real page blank: a missing global, a
 * wrong load order, or a `require` that silently returned undefined would all
 * be invisible. This harness closes that gap.
 *
 *   node tests/capitol_site/browser_harness.js <fixture-dir> <now-iso>
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SITE = path.resolve(__dirname, "..", "..", "capitol", "site");
const dir = process.argv[2];
const nowIso = process.argv[3] || "2026-08-11T06:00:00Z";

const events = {};
const appended = {innerHTML: null, attributes: {}};

const sandbox = {
  console: console,
  Math: Math,
  Date: Date,
  JSON: JSON,
  RegExp: RegExp,
  isFinite: isFinite,
  isNaN: isNaN,
  Object: Object,
  Array: Array,
  String: String,
  Number: Number,
  Promise: Promise,
  // Deliberately absent: `module`, `require`, `exports`, `process`.
  fetch: function () { return Promise.reject(new Error("no network in this harness")); },
  document: {
    readyState: "loading",
    body: {
      getAttribute: function (name) { return name === "data-page" ? "index" : null; },
      setAttribute: function (name, value) { appended.attributes[name] = value; }
    },
    getElementById: function (id) {
      return id === "app" ? appended : null;
    },
    addEventListener: function (name, handler) { events[name] = handler; }
  }
};
sandbox.globalThis = sandbox;
sandbox.window = sandbox;
sandbox.self = sandbox;

const context = vm.createContext(sandbox);

["js/rules.js", "js/viewmodel.js", "js/arenamap.js", "js/render.js", "js/boot.js"].forEach(
  function (rel) {
    vm.runInContext(fs.readFileSync(path.join(SITE, rel), "utf8"), context, {filename: rel});
  }
);

function read(name) {
  const p = path.join(dir, name + ".json");
  if (!fs.existsSync(p)) { return null; }
  try { return JSON.parse(fs.readFileSync(p, "utf8")); } catch (e) { return null; }
}

const files = {};
sandbox.CapitolBoot.SNAPSHOTS.forEach(function (n) { files[n] = read(n); });

const pages = {};
Object.keys(sandbox.CapitolBoot.PAGE_NEEDS).forEach(function (page) {
  pages[page] = sandbox.CapitolBoot.pageMarkup(page, files, nowIso);
});

process.stdout.write(JSON.stringify({
  globals: ["CAPITOL_RULES", "CapitolVM", "CapitolMap", "CapitolRender", "CapitolBoot"]
    .filter(function (n) { return typeof sandbox[n] !== "undefined"; }),
  deferred_to_dom_ready: typeof events.DOMContentLoaded === "function",
  pages: pages
}));
