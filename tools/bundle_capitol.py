"""``python tools/bundle_capitol.py`` — the Capitol as one self-contained file.

The Capitol is served as eight static pages that fetch ``./data/<name>.json``
beside themselves (``capitol/site/README.md``). That is the right shape for the
home node and the wrong shape for *looking at it from a phone on the train*,
which needs a single file with no server and no directory.

This bundler produces exactly that: one HTML document with the stylesheet, the
five scripts and the ten snapshots inlined, and a nav that switches pages
without a navigation. **It changes nothing about the site.** The CSS and the JS
are copied in byte-for-byte, the snapshot JSON is the exporter's own output, and
the page shells differ only in the four things that actually differ between them
(title, ``data-page``, the sub-line, and which nav item is current) — verified
by diffing the shells, which are otherwise identical.

The one substitution is ``fetch``: the bundled page resolves
``./data/<name>.json`` out of an embedded object instead of off a server. It is
a strictly smaller network surface than the site's — the bundle makes no request
to anything, ever — so the guarantee ``tests/capitol_site/test_static_hygiene.py``
exists to protect is preserved rather than weakened. ``capitol/site/`` itself is
not read from or written to by this script beyond opening its files.

Absent snapshots are not an error here any more than they are for the exporter:
a name with no file on disk is embedded as ``null``, which is the same value
``boot.js`` already gets from a failed fetch, and the page renders its
could-not-read state. Run ``python -m capitol.export`` first for a full picture.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SITE = _REPO_ROOT / "capitol" / "site"
_DEFAULT_SNAPSHOTS = _REPO_ROOT / "data" / "capitol"
_DEFAULT_OUT = _REPO_ROOT / "data" / "capitol" / "capitol-bundle.html"

#: Script order is load-bearing: rules/viewmodel/arenamap/render publish onto
#: globalThis and boot.js consumes them. Same order as every page's shell.
_PURE_SCRIPTS = ("rules.js", "viewmodel.js", "arenamap.js", "render.js")

#: The frozen snapshot list from boot.js. Kept here as data rather than parsed
#: out of the script, so a rename in either place fails loudly at review.
_SNAPSHOTS = (
    "meta",
    "arena_map",
    "cornucopia",
    "tributes",
    "verdicts",
    "calibration",
    "fillsim",
    "safeguards",
    "spend",
    "trials",
)

#: Nav order, and the page each entry drives. Mirrors the shells' <nav>.
_PAGES = (
    ("index", "Arena Map"),
    ("cockpit", "Cockpit"),
    ("tributes", "Tributes"),
    ("calibration", "Calibration trail"),
    ("fillsim", "Fill-sim honesty"),
    ("safeguards", "Safeguards"),
    ("gauntlet", "Gauntlet walk"),
    ("killwall", "Kill wall"),
    ("glossary", "Plain language"),
)

_SUB_RE = re.compile(r'<p class="page-sub">(.*?)</p>', re.DOTALL)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def page_subs(site: Path) -> Dict[str, str]:
    """The one line of prose that differs per page, lifted from each shell."""
    subs = {}
    for page, _label in _PAGES:
        shell = site / ("index.html" if page == "index" else page + ".html")
        match = _SUB_RE.search(_read(shell))
        if match is None:
            raise SystemExit("no page-sub found in {}".format(shell))
        subs[page] = match.group(1).strip()
    return subs


def load_snapshots(snapshot_dir: Path) -> Dict[str, Optional[dict]]:
    """Every frozen name, present ones parsed and absent ones explicitly None.

    Absent is embedded rather than omitted so the page distinguishes "the
    bundler looked and there was no file" from "the bundler forgot", the same
    distinction the CONTRACT draws between empty and unavailable.
    """
    out: Dict[str, Optional[dict]] = {}
    for name in _SNAPSHOTS:
        path = snapshot_dir / (name + ".json")
        if path.is_file():
            out[name] = json.loads(_read(path))
        else:
            out[name] = None
    return out


def _script_payload(source: str) -> str:
    """Inline a script safely: only ``</script`` can end the enclosing element."""
    return source.replace("</script", "<\\/script")


def build(site: Path, snapshot_dir: Path) -> str:
    css = _read(site / "css" / "capitol.css")
    pure = [(name, _read(site / "js" / name)) for name in _PURE_SCRIPTS]
    boot = _read(site / "js" / "boot.js")
    snapshots = load_snapshots(snapshot_dir)
    subs = page_subs(site)

    present = sum(1 for v in snapshots.values() if v is not None)
    nav_items = "\n".join(
        '      <li><button type="button" class="navbtn" data-goto="{page}">{label}</button></li>'.format(
            page=page, label=label
        )
        for page, label in _PAGES
    )

    # json.dumps twice: once to the JSON text, once to a JS string literal that
    # cannot terminate the script element. Parsed with JSON.parse at boot.
    embedded = json.dumps(json.dumps(snapshots, sort_keys=True))
    subs_js = json.dumps(subs, sort_keys=True)

    parts: List[str] = []
    # First, before any non-ASCII byte: the file is opened straight from disk
    # as well as through servers, and without this the middle dots render as
    # mojibake in any context that defaults to latin-1.
    parts.append('<meta charset="utf-8">')
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    parts.append("<title>The Capitol</title>")
    parts.append("<style>\n{}\n</style>".format(css))
    parts.append(
        """<style>
/* Bundle-only: the nav is buttons here rather than links, because there is no
   second document to navigate to. Styled to match the site's own nav exactly. */
.navbtn {
  font: inherit; color: inherit; background: none; border: 0;
  padding: 0; margin: 0; cursor: pointer; text-decoration: none;
}
.navbtn:focus-visible { outline: 2px solid var(--gold); outline-offset: 3px; }
</style>"""
    )
    parts.append(
        """<div class="wrap">

<header class="masthead masthead--bundle">
  <h1>The Capitol</h1>
  <p class="tagline">THE TRADING GAMES · read-only · every number carries its age</p>
  <nav aria-label="Capitol sections">
    <ul class="nav">
{nav}
    </ul>
  </nav>
</header>

<p class="page-sub" id="page-sub"></p>

<main id="app">
  <p class="footnote">Reading the embedded snapshots…</p>
</main>

<p class="footnote">Bundled from the exporter's snapshots: {present} of {total} present.
This file makes no network request of any kind.</p>

</div>""".format(nav=nav_items, present=present, total=len(_SNAPSHOTS))
    )

    script_blocks = "\n".join(
        "/* ---- {name} ---- */\n{body}".format(name=name, body=_script_payload(body))
        for name, body in pure
    )

    parts.append(
        """<script>
(function () {{
  "use strict";

  var SNAPSHOTS = JSON.parse({embedded});
  var SUBS = {subs};

  /* The site's only network call, answered locally. Anything else rejects —
     the bundle is offline by construction, not by convention. */
  window.fetch = function (url) {{
    var match = /^\\.\\/data\\/([a-z0-9_]+)\\.json$/.exec(String(url));
    if (!match) {{
      return Promise.reject(new Error("the Capitol bundle makes no requests"));
    }}
    var body = SNAPSHOTS[match[1]];
    if (body === undefined || body === null) {{
      return Promise.resolve({{ok: false, status: 404}});
    }}
    return Promise.resolve({{
      ok: true,
      status: 200,
      json: function () {{ return Promise.resolve(body); }}
    }});
  }};

{scripts}

  var BOOT_SOURCE = {boot};

  function show(page) {{
    document.body.setAttribute("data-page", page);
    document.body.removeAttribute("data-ready");
    var sub = document.getElementById("page-sub");
    if (sub) {{ sub.innerHTML = SUBS[page] || ""; }}
    var list = document.querySelectorAll(".navbtn");
    for (var i = 0; i < list.length; i++) {{
      var current = list[i].getAttribute("data-goto") === page;
      if (current) {{ list[i].setAttribute("aria-current", "page"); }}
      else {{ list[i].removeAttribute("aria-current"); }}
    }}
    var host = document.getElementById("app");
    if (host) {{ host.innerHTML = '<p class="footnote">Reading the embedded snapshots…</p>'; }}
    /* Re-running boot.js is how the page changes: it is an IIFE that reads
       data-page and renders into #app, so re-executing it re-renders. */
    var el = document.createElement("script");
    el.textContent = BOOT_SOURCE;
    document.body.appendChild(el);
    document.body.removeChild(el);
  }}

  document.addEventListener("click", function (event) {{
    var button = event.target.closest && event.target.closest(".navbtn");
    if (!button) {{ return; }}
    event.preventDefault();
    show(button.getAttribute("data-goto"));
  }});

  show("index");
}})();
</script>""".format(
            embedded=embedded,
            subs=subs_js,
            scripts=script_blocks,
            boot=json.dumps(boot),
        )
    )

    return "\n\n".join(parts) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python tools/bundle_capitol.py",
        description="Bundle the Capitol into one self-contained, offline HTML file.",
    )
    parser.add_argument("--out", default=str(_DEFAULT_OUT), help="output path")
    parser.add_argument(
        "--snapshots",
        default=str(_DEFAULT_SNAPSHOTS),
        help="directory holding the exporter's JSON (default: data/capitol)",
    )
    args = parser.parse_args(argv)

    snapshot_dir = Path(args.snapshots)
    html = build(_SITE, snapshot_dir)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")

    snapshots = load_snapshots(snapshot_dir)
    missing = [n for n, v in snapshots.items() if v is None]
    print("capitol bundle → {} ({:,} bytes)".format(out, len(html.encode("utf-8"))))
    print("  snapshots embedded: {} of {}".format(len(_SNAPSHOTS) - len(missing), len(_SNAPSHOTS)))
    if missing:
        print("  absent (render as could-not-read): {}".format(", ".join(missing)))
        print("  run `python -m capitol.export` first for a full picture")
    return 0


if __name__ == "__main__":
    sys.exit(main())
