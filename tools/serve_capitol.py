#!/usr/bin/env python3
"""Serve the static Capitol locally with caching switched off.

`python3 -m http.server` sends `Last-Modified` and nothing else, and Safari
in particular keeps serving a cached `boot.js` / `capitol.css` across a plain
reload — so after a `git pull` the pages fetch fresh snapshots (those are
requested with `cache: "no-store"`) but run last week's layout code. On
2026-09-12 that showed the operator the old scaled-frame Atlas an hour after
the fluid one had been pulled (D-147). This server answers every request
with `Cache-Control: no-store`, so what is on disk is what the browser runs.

    python tools/serve_capitol.py            # http://localhost:8765/
    python tools/serve_capitol.py 8770       # another port

Serves `capitol/site/` (the pages fetch `./data/<name>.json` from there —
export into it first: `python -m capitol.export --out capitol/site/data`).
Binds to localhost only; the droplet's Capitol is served by its own unit.
"""
from __future__ import annotations

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "capitol" / "site"


class NoStoreHandler(SimpleHTTPRequestHandler):
    """SimpleHTTPRequestHandler that forbids caching and never answers 304."""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("Pragma", "no-cache")
        super().end_headers()

    def send_head(self):
        # a conditional request must not short-circuit to 304: drop the
        # validators so the base class always sends the body
        for header in ("If-Modified-Since", "If-None-Match"):
            if header in self.headers:
                del self.headers[header]
        return super().send_head()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    port = int(args[0]) if args else 8765
    if not SITE.is_dir():
        print(f"no site at {SITE}", file=sys.stderr)
        return 2
    handler = partial(NoStoreHandler, directory=str(SITE))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"Serving the Capitol from {SITE} at http://localhost:{port}/ (no-store; Ctrl-C stops it)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
