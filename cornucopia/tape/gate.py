"""The droplet side of shipping (D-193): what ``ops/actions-gate.sh``'s ``tape-*`` arms run.

    python -m cornucopia.tape.gate --root <root> compact
    python -m cornucopia.tape.gate --root <root> days
    python -m cornucopia.tape.gate --root <root> pull  <channel> <feed> <date> <file>
    python -m cornucopia.tape.gate --root <root> prune <channel> <feed> <date> <digest>

The shell gate validates every argument against a strict pattern first; this
module validates them again (same patterns, from ``layout``) and additionally
against what is on disk. Nothing here reads a secret or knows about R2: the
droplet holds no cloud credential (D-191 §1), so whether a day is "shipped" is
decided by the runner, which can see R2, and a prune happens only on a digest
the runner computed from bytes it re-read out of R2.

* ``compact`` — the one rewrite: closed, uncompacted feed-days → one file each.
* ``days``    — JSON of every closed, compacted feed-day, with each file's
  sha256 recomputed from the bytes on disk (not copied from the manifest) and
  the day digest. A file whose bytes disagree with its manifest is reported
  under ``mismatch`` and the runner refuses to ship that day.
* ``pull``    — the raw bytes of one listed file of a ready day, on stdout.
* ``prune``   — deletes one local day only if it is ready, older than
  ``PRUNE_MIN_AGE_DAYS``, has no unlisted tape file, and the argument equals
  the digest recomputed now. Otherwise it refuses and deletes nothing.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import compact as C
from . import files as F
from . import layout as L
from . import manifest as M

PRUNE_MIN_AGE_DAYS = 14
EXIT_REFUSED = 65


class Refused(Exception):
    """The gate declines; nothing was changed."""


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _channels() -> Sequence[str]:
    from ..recorder import schemas as S

    return tuple(S.SCHEMAS)


def _age_days(date: str, now: _dt.datetime) -> int:
    return (now.date() - _dt.date.fromisoformat(date)).days


def _ready(root: Path, channel: str, feed: str, date: str, now: _dt.datetime) -> Dict[str, Any]:
    """The day's manifest if it is closed, compacted and unmarked; else Refused(reason)."""
    if channel not in _channels():
        raise Refused(f"unknown channel {channel!r}")
    d = L.day_dir(root, channel, feed, date)
    if not d.is_dir():
        raise Refused(f"no local day {channel}/{feed}/{date}")
    if not C.is_closed(root, channel, date, now):
        raise Refused(f"{channel}/{feed}/{date} is not closed yet")
    if (d / L.COMPACTING_MARKER).exists():
        raise Refused(f"{channel}/{feed}/{date} has an unfinished compaction; run tape-compact")
    man = M.read(d / L.MANIFEST_NAME)
    if man is None or not man["files"]:
        raise Refused(f"{channel}/{feed}/{date} has no manifest")
    M.validate(man, channel, feed, date)
    if not any(L.COMPACT_RE.match(f["name"]) for f in man["files"]):
        raise Refused(f"{channel}/{feed}/{date} is not compacted yet; run tape-compact")
    return man


def compact(root: Path, now: Optional[_dt.datetime] = None) -> List[str]:
    return C.compact_closed(root, now or _now(), _channels())


def days(root: Path, now: Optional[_dt.datetime] = None) -> Dict[str, Any]:
    now = now or _now()
    ready: List[Dict[str, Any]] = []
    waiting: List[Dict[str, str]] = []
    for channel, feed, date, d in C.iter_days(root, _channels()):
        try:
            man = _ready(root, channel, feed, date, now)
        except Refused as why:
            waiting.append({"channel": channel, "feed": feed, "date": date, "reason": str(why)})
            continue
        files, mismatch = [], []
        for f in man["files"]:
            path = d / f["name"]
            actual = M.sha256_file(path) if path.exists() else None
            if actual != f["sha256"]:
                mismatch.append(f["name"])
            files.append(dict(f, sha256=actual or "missing"))
        ready.append({
            "channel": channel, "feed": feed, "date": date,
            "age_days": _age_days(date, now),
            "digest": M.day_digest(files),
            "files": files,
            "mismatch": mismatch,
        })
    return {
        "schema": "tape-days/v1",
        "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prune_min_age_days": PRUNE_MIN_AGE_DAYS,
        "days": ready,
        "waiting": waiting,
    }


def pull(root: Path, channel: str, feed: str, date: str, name: str, out: Any,
         now: Optional[_dt.datetime] = None) -> int:
    L.check_live_file(name)
    man = _ready(root, channel, feed, date, now or _now())
    if not any(f["name"] == name for f in man["files"]):
        raise Refused(f"{name} is not listed in {channel}/{feed}/{date}")
    path = L.day_dir(root, channel, feed, date) / name
    sent = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            out.write(block)
            sent += len(block)
    out.flush()
    return sent


def prune(root: Path, channel: str, feed: str, date: str, digest: str,
          now: Optional[_dt.datetime] = None) -> str:
    if not L.SHA256_RE.match(digest or ""):
        raise Refused("digest must be 64 lowercase hex characters")
    now = now or _now()
    d = L.day_dir(root, channel, feed, date)
    if not d.is_dir():
        raise Refused(f"no local day {channel}/{feed}/{date}")
    with F.dir_lock(d):
        man = _ready(root, channel, feed, date, now)
        age = _age_days(date, now)
        if age <= PRUNE_MIN_AGE_DAYS:
            raise Refused(f"{channel}/{feed}/{date} is {age} days old; prune needs more than {PRUNE_MIN_AGE_DAYS}")
        listed = {f["name"] for f in man["files"]}
        stray = sorted(p.name for p in d.iterdir()
                       if p.name.endswith(".parquet") and not p.name.startswith(".") and p.name not in listed)
        if stray:
            raise Refused(f"{channel}/{feed}/{date} holds unlisted tape files {stray}; not pruning")
        actual = [dict(f, sha256=M.sha256_file(d / f["name"])) for f in man["files"]]
        local = M.day_digest(actual)
        if local != digest:
            raise Refused(f"{channel}/{feed}/{date}: digest {digest[:12]}… does not match the local "
                          f"files ({local[:12]}…); not pruning")
        rows = sum(int(f["rows"]) for f in man["files"])
        shutil.rmtree(d)
    for parent in (d.parent, d.parent.parent):
        try:
            parent.rmdir()
        except OSError:
            break
    return f"PRUNED {channel} {feed} {date}: {len(actual)} file(s), {rows} rows, digest {digest[:12]}…"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cornucopia.tape.gate")
    ap.add_argument("--root", required=True, type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("compact")
    sub.add_parser("days")
    for name, last in (("pull", "file"), ("prune", "digest")):
        p = sub.add_parser(name)
        for arg in ("channel", "feed", "date", last):
            p.add_argument(arg)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "compact":
            lines = compact(args.root)
            print("\n".join(lines) if lines else "nothing to compact")
        elif args.cmd == "days":
            print(json.dumps(days(args.root), sort_keys=True))
        elif args.cmd == "pull":
            pull(args.root, args.channel, args.feed, args.date, args.file, sys.stdout.buffer)
        else:
            print(prune(args.root, args.channel, args.feed, args.date, args.digest))
    except (Refused, L.LayoutError, M.ManifestError) as why:
        print(f"REFUSED: {why}", file=sys.stderr if args.cmd == "pull" else sys.stdout)
        return EXIT_REFUSED
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
