"""Build-wide provenance: when this export ran, and against which commit.

``docs/visual-layer.md`` makes provenance a rule that holds on every page
forever ("every number carries its producing record and its as-of age"). The
exporter's half is stamping the commit and the build time onto every file
(``capitol/CONTRACT.md`` rule 2: ``generated_at_utc``, ``git_sha``,
``git_dirty``); the site's half is refusing to render a number without them.

Two deliberate omissions:

* **No absolute paths.** Not the repo root, not the output directory. These
  files ship to GitHub Pages when the repo goes public, and ``/Users/<name>/``
  is exactly the incidental leak a scrub pass would have to catch.
* **No ages, only timestamps.** Nothing here computes "hours since"; the site
  derives age from ``generated_at_utc`` at render time. An age baked into a
  file is wrong the moment the file is read, *and* would make two exports over
  identical inputs differ — destroying the determinism guard that proves the
  exporter has no hidden state.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

#: git is local and instant; anything past this is a broken environment, not
#: slow disk, and a nightly export must not hang on it.
_GIT_TIMEOUT_SECONDS = 10


def utc_now_iso(now: "Optional[datetime]" = None) -> str:
    """``2026-08-11T09:14:22Z`` — second resolution, always UTC, always ``Z``.

    Second resolution because the value is shown to a human as "snapshot age",
    and because a coarser stamp makes accidental non-determinism elsewhere in
    the file easier to spot in a diff.
    """
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: "Optional[str]") -> "Optional[datetime]":
    """Best-effort parse of a timestamp the repo produced, or ``None``.

    Used only to decide whether a record counts as "touched in the last 24h"
    (CONTRACT's ``accent`` dot). A value this cannot parse yields ``None``,
    which renders as an ordinary filled dot — an unreadable timestamp must
    never promote a record to "recent activity".
    """
    if not text:
        return None
    candidate = str(text).strip().replace("Z", "+00:00")
    for suffix in ("", "T00:00:00+00:00"):
        try:
            parsed = datetime.fromisoformat(candidate + suffix)
        except ValueError:
            continue
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _git(repo_root: "Path", *args: str) -> "Optional[str]":
    """Run one read-only git command, or return None if git cannot answer.

    A checkout exported from a tarball has no ``.git``, and no git binary is
    guaranteed either. That is a legitimate state — the snapshot is still
    honest, it just cannot name a commit — so it degrades to ``None`` and the
    null is visible in the file rather than replaced by a guess.
    """
    try:
        completed = subprocess.run(
            ("git",) + args,
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", errors="replace").strip()


@dataclass(frozen=True)
class BuildProvenance:
    """The build-wide facts every snapshot repeats (CONTRACT rule 2)."""

    generated_at_utc: str
    git_sha: "Optional[str]"
    git_dirty: "Optional[bool]"

    def to_object(self) -> "dict":
        return {
            "generated_at_utc": self.generated_at_utc,
            "git_sha": self.git_sha,
            "git_dirty": self.git_dirty,
        }


def build_provenance(
    repo_root: "Path",
    now: "Optional[datetime]" = None,
) -> BuildProvenance:
    """Collect commit + build time for ``repo_root``.

    ``git_dirty`` is ``None`` (not ``False``) when git could not be asked — the
    same three-state honesty the envelope uses, one level down. "The tree is
    clean" and "we do not know whether the tree is clean" are different claims,
    and a green commit badge for the second one is a lie.
    """
    sha = _git(repo_root, "rev-parse", "HEAD")
    dirty: "Optional[bool]" = None
    if sha is not None:
        porcelain = _git(repo_root, "status", "--porcelain")
        dirty = None if porcelain is None else bool(porcelain)
    return BuildProvenance(
        generated_at_utc=utc_now_iso(now), git_sha=sha, git_dirty=dirty
    )
