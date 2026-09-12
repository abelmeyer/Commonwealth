#!/usr/bin/env python3
"""Serve the static Capitol locally with caching switched off — and, with
``--every``, keep re-exporting the snapshots it serves.

`python3 -m http.server` sends `Last-Modified` and nothing else, and Safari
in particular keeps serving a cached `boot.js` / `capitol.css` across a plain
reload — so after a `git pull` the pages fetch fresh snapshots (those are
requested with `cache: "no-store"`) but run last week's layout code. On
2026-09-12 that showed the operator the old scaled-frame Atlas an hour after
the fluid one had been pulled (D-147). This server answers every request
with `Cache-Control: no-store`, so what is on disk is what the browser runs.

    python tools/serve_capitol.py                      # http://localhost:8765/
    python tools/serve_capitol.py 8770                 # another port
    python tools/serve_capitol.py --every 600          # re-export while it serves

Serves `capitol/site/` (the pages fetch `./data/<name>.json` from there).
Binds to localhost only; the droplet's Capitol is served by its own unit.

``--every N`` (D-153) runs the exporter once at startup and then every N
seconds in a background thread, into the directory being served. It is the
home node's equivalent of the droplet's `commonwealth-capitol-export.timer`,
and the two are independent: this flag changes nothing on the droplet. Two
properties matter and are tested:

* **Nothing half-written is ever served.** Each export is built in a staging
  directory and moved into place file by file with :func:`os.replace`, which
  is atomic — a reader gets the whole old file or the whole new one, never a
  truncated one. Writing straight into the served directory would not be:
  ``capitol/export`` writes each snapshot with ``write_text``, which truncates
  first, and a GET landing in that window would read an empty or partial file
  and the page would render "could not read" over perfectly good data.
* **A failed export changes nothing.** It is logged, the last good snapshot
  stays exactly where it is, and the server keeps serving. An exporter that
  raises must never take the page down with it.

Without ``--every`` the server is what it always was: it re-exports nothing,
and the snapshots on disk are whatever the last `python -m capitol.export`
put there.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE = REPO_ROOT / "capitol" / "site"
DATA = SITE / "data"

#: Staging lives inside the served directory so the move is same-filesystem
#: (os.replace is only atomic within one filesystem). The name is a dot-prefix
#: no page ever asks for, and `capitol/site/data/.gitignore` ignores it.
STAGING_NAME = ".export-staging"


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


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def _default_exporter(out_dir: "Path", recorder_url: "Optional[str]"):
    """The real exporter, imported late so `--help` costs nothing."""
    from capitol.export.runner import export_all

    return export_all(REPO_ROOT, out_dir, recorder_url=recorder_url)


def export_into(
    out_dir: "Path",
    recorder_url: "Optional[str]" = None,
    exporter: "Optional[Callable]" = None,
) -> "Tuple[Tuple[str, ...], Optional[str]]":
    """Export into ``out_dir`` without ever exposing a partial file.

    Returns the filenames moved into place and the exporter's remote note (if
    it has one). Raises whatever the exporter raises — the caller decides that
    a failure is survivable, because only the caller knows there is a last good
    snapshot worth keeping.
    """
    run = exporter or _default_exporter
    out_dir.mkdir(parents=True, exist_ok=True)
    staging = out_dir / STAGING_NAME
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        result = run(staging, recorder_url)
        written = sorted(path.name for path in staging.glob("*.json"))
        if not written:
            raise RuntimeError(f"the exporter wrote no snapshot into {staging}")
        for name in written:
            # atomic, and same-filesystem by construction: a reader mid-export
            # sees the previous file in full, then the new one in full
            os.replace(staging / name, out_dir / name)
        return tuple(written), getattr(result, "remote_note", None)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def export_and_report(
    out_dir: "Path",
    recorder_url: "Optional[str]" = None,
    exporter: "Optional[Callable]" = None,
    log: "Optional[Callable[[str], None]]" = None,
) -> bool:
    """One export, one line of output. Never raises: the server outlives it."""
    say = log or print
    try:
        written, note = export_into(out_dir, recorder_url, exporter)
    except BaseException as exc:  # noqa: BLE001 - a broken exporter must not stop the server
        say(
            f"[{_stamp()}] capitol export FAILED — {type(exc).__name__}: {exc} "
            "(the last good snapshot is untouched and still being served)"
        )
        return False
    line = f"[{_stamp()}] capitol export → {len(written)} files into {out_dir}"
    if note:
        line += f" · {note}"
    say(line)
    return True


def refresh_loop(
    out_dir: "Path",
    every: float,
    stop: "threading.Event",
    recorder_url: "Optional[str]" = None,
    exporter: "Optional[Callable]" = None,
    log: "Optional[Callable[[str], None]]" = None,
) -> None:
    """Re-export every ``every`` seconds until ``stop`` is set."""
    while not stop.wait(every):
        export_and_report(out_dir, recorder_url, exporter, log)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/serve_capitol.py",
        description=(
            "Serve capitol/site/ on localhost with Cache-Control: no-store, optionally "
            "re-exporting the snapshots on a timer."
        ),
    )
    parser.add_argument(
        "port",
        nargs="?",
        type=int,
        default=8765,
        help="port to bind on localhost (default: 8765)",
    )
    parser.add_argument(
        "--every",
        type=float,
        default=None,
        metavar="N",
        help=(
            "re-run the exporter into the served directory every N seconds, and once at "
            "startup. Off by default, in which case this server exports nothing and serves "
            "whatever `python -m capitol.export --out capitol/site/data` last wrote."
        ),
    )
    parser.add_argument(
        "--recorder-url",
        default=None,
        metavar="URL",
        help=(
            "passed straight to the exporter: the recorder node's own snapshot directory, "
            "whose recorder.json and cornucopia.json are adopted in place of this machine's "
            "view (D-149). Only meaningful with --every."
        ),
    )
    return parser


def main(argv: "Optional[Sequence[str]]" = None, exporter: "Optional[Callable]" = None) -> int:
    args = build_parser().parse_args(argv)
    if not SITE.is_dir():
        print(f"no site at {SITE}", file=sys.stderr)
        return 2
    if args.every is not None and args.every <= 0:
        print("--every takes a positive number of seconds", file=sys.stderr)
        return 2
    if args.recorder_url and args.every is None:
        print("--recorder-url does nothing without --every", file=sys.stderr)
        return 2

    stop = threading.Event()
    if args.every is not None:
        print(f"Re-exporting into {DATA} every {args.every:g}s (Ctrl-C stops it)")
        export_and_report(DATA, args.recorder_url, exporter)
        worker = threading.Thread(
            target=refresh_loop,
            args=(DATA, args.every, stop, args.recorder_url, exporter),
            name="capitol-export",
            daemon=True,
        )
        worker.start()

    handler = partial(NoStoreHandler, directory=str(SITE))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as httpd:
        print(
            f"Serving the Capitol from {SITE} at http://localhost:{args.port}/ "
            "(no-store; Ctrl-C stops it)"
        )
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
