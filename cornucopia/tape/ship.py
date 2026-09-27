"""The runner side of shipping (D-193): droplet tape → R2, verified, then pruned.

Runs on a GitHub-hosted runner (``.github/workflows/tape-ship.yml`` via
``tools/tape_ship.py``). Standard library only, plus ``boto3`` for the real
bucket, so the runner installs nothing else. Every step that matters is a
re-read:

1. ``tape-compact`` on the droplet (close yesterday), then ``tape-days``.
2. Per ready feed-day: read R2's manifest for it. A local file R2 already holds
   under the same name and sha256 is skipped. Any other file is pulled
   (``tape-pull``), its sha256 checked against the listing, uploaded, **read
   back from R2 and re-hashed**. The same name with a different hash in R2 is
   a refusal — never an overwrite (it would also clobber a W12 ``hist-*``).
3. The R2 manifest is merged (union by name) and written, then read back.
4. Only for a day older than the prune age: every local file is read back
   from R2 once more and hashed; the day digest is computed from *those*
   hashes over exactly the local file names, and only then is ``tape-prune``
   called with it. The droplet recomputes the digest from its own bytes and
   deletes nothing unless they agree.

Credentials never appear in output: errors from the bucket are reported by
exception type and object key only.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import manifest as M

PREFIX = "tape/v1"


# -- the two ends -------------------------------------------------------------

class DirStore:
    """A local directory standing in for the bucket (tests, and a dry rehearsal)."""

    def __init__(self, root: "str | Path") -> None:
        self.root = Path(root)

    def get(self, key: str) -> Optional[bytes]:
        path = self.root / key
        return path.read_bytes() if path.exists() else None

    def put(self, key: str, data: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class R2Store:
    """Cloudflare R2 through its S3 API. Reads the four ``R2_*`` variables; prints none."""

    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        import boto3  # runner-only dependency

        env = dict(os.environ if env is None else env)
        missing = [k for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
                   if not env.get(k)]
        if missing:
            raise SystemExit(f"missing secret(s): {', '.join(missing)}")
        self.bucket = env["R2_BUCKET"]
        self._s3 = boto3.client(
            "s3",
            endpoint_url=f"https://{env['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
            aws_access_key_id=env["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=env["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
        )

    def get(self, key: str) -> Optional[bytes]:
        try:
            return self._s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except self._s3.exceptions.NoSuchKey:
            return None
        except Exception as exc:  # noqa: BLE001 - re-raised without the client's message
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"):
                return None
            raise RuntimeError(f"R2 get {key} failed ({type(exc).__name__} {code})") from None

    def put(self, key: str, data: bytes) -> None:
        try:
            self._s3.put_object(Bucket=self.bucket, Key=key, Body=data)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            raise RuntimeError(f"R2 put {key} failed ({type(exc).__name__} {code})") from None


class SshDroplet:
    """The droplet's gate over ssh — each call is one allowlisted action."""

    def __init__(self, host: str, key: str) -> None:
        self._base = ["ssh", "-i", key, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                      "-o", "ConnectTimeout=20", f"root@{host}"]

    def _run(self, command: str) -> Tuple[int, bytes, bytes]:
        proc = subprocess.run(self._base + [command], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=900)
        return proc.returncode, proc.stdout, proc.stderr

    def compact(self) -> str:
        rc, out, err = self._run("tape-compact")
        if rc != 0:
            raise RuntimeError(f"tape-compact exited {rc}: {(out + err).decode(errors='replace')[-500:]}")
        return out.decode(errors="replace")

    def days(self) -> Dict[str, Any]:
        rc, out, err = self._run("tape-days")
        if rc != 0:
            raise RuntimeError(f"tape-days exited {rc}: {(out + err).decode(errors='replace')[-500:]}")
        return json.loads(out.decode("utf-8"))

    def pull(self, channel: str, feed: str, date: str, name: str) -> bytes:
        rc, out, err = self._run(f"tape-pull {channel} {feed} {date} {name}")
        if rc != 0:
            raise RuntimeError(f"tape-pull exited {rc}: {err.decode(errors='replace')[-300:]}")
        return out

    def prune(self, channel: str, feed: str, date: str, digest: str) -> Tuple[bool, str]:
        rc, out, err = self._run(f"tape-prune {channel} {feed} {date} {digest}")
        return rc == 0, (out + err).decode(errors="replace").strip()


class LocalDroplet:
    """The gate's functions in-process over a local root — the tests' stand-in for ssh."""

    def __init__(self, root: "str | Path", now: Any = None) -> None:
        self.root = Path(root)
        self.now = now

    def compact(self) -> str:
        from . import gate

        return "\n".join(gate.compact(self.root, self.now))

    def days(self) -> Dict[str, Any]:
        from . import gate

        return json.loads(json.dumps(gate.days(self.root, self.now)))

    def pull(self, channel: str, feed: str, date: str, name: str) -> bytes:
        import io

        from . import gate

        buf = io.BytesIO()
        gate.pull(self.root, channel, feed, date, name, buf, self.now)
        return buf.getvalue()

    def prune(self, channel: str, feed: str, date: str, digest: str) -> Tuple[bool, str]:
        from . import gate

        try:
            return True, gate.prune(self.root, channel, feed, date, digest, self.now)
        except gate.Refused as why:
            return False, f"REFUSED: {why}"


# -- the procedure ------------------------------------------------------------

@dataclass
class ShipReport:
    days_seen: int = 0
    files_uploaded: int = 0
    bytes_uploaded: int = 0
    days_verified: int = 0
    pruned: List[str] = field(default_factory=list)
    refused_prunes: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        return (f"days={self.days_seen} verified={self.days_verified} uploaded={self.files_uploaded} "
                f"({self.bytes_uploaded} B) pruned={len(self.pruned)} "
                f"prune_refused={len(self.refused_prunes)} errors={len(self.errors)}")


def _key(channel: str, feed: str, date: str, name: str) -> str:
    return f"{PREFIX}/{channel}/{feed}/{date}/{name}"


def ship(droplet: Any, store: Any, *, dry_run: bool = False,
         log: Callable[[str], None] = print) -> ShipReport:
    report = ShipReport()
    if not dry_run:
        compacted = droplet.compact().strip()
        if compacted:
            log(f"compact: {compacted}")
    listing = droplet.days()
    prune_age = int(listing.get("prune_min_age_days", 14))
    for day in listing.get("days", []):
        report.days_seen += 1
        ch, feed, date = day["channel"], day["feed"], day["date"]
        where = f"{ch}/{feed}/{date}"
        try:
            _ship_day(droplet, store, day, prune_age, dry_run, report, log)
        except Exception as exc:  # noqa: BLE001 - one bad day must not stop the rest
            report.errors.append(f"{where}: {exc}")
            log(f"ERROR {where}: {exc}")
    return report


def _ship_day(droplet: Any, store: Any, day: Dict[str, Any], prune_age: int, dry_run: bool,
              report: ShipReport, log: Callable[[str], None]) -> None:
    ch, feed, date = day["channel"], day["feed"], day["date"]
    where = f"{ch}/{feed}/{date}"
    if day.get("mismatch"):
        raise RuntimeError(f"local files disagree with their manifest: {day['mismatch']}; not shipping")
    man_key = _key(ch, feed, date, M.MANIFEST_NAME)
    raw = store.get(man_key)
    remote = M.loads(raw) if raw is not None else None
    held = {f["name"]: f for f in (remote or {}).get("files", [])}
    local = day["files"]
    for f in local:
        prior = held.get(f["name"])
        if prior is not None and prior["sha256"] != f["sha256"]:
            raise RuntimeError(f"R2 already holds {f['name']} with a different sha256; refusing to overwrite")
    todo = [f for f in local if f["name"] not in held]
    if dry_run:
        log(f"DRY {where}: would upload {len(todo)} of {len(local)} file(s)")
        return
    for f in todo:
        data = droplet.pull(ch, feed, date, f["name"])
        if M.sha256_bytes(data) != f["sha256"] or len(data) != int(f["bytes"]):
            raise RuntimeError(f"{f['name']} pulled with the wrong sha256/size; not uploading")
        key = _key(ch, feed, date, f["name"])
        store.put(key, data)
        back = store.get(key)
        if back is None or M.sha256_bytes(back) != f["sha256"]:
            raise RuntimeError(f"{key} did not read back from R2 with its sha256")
        report.files_uploaded += 1
        report.bytes_uploaded += len(data)
    incoming = M.new_manifest(ch, feed, date, [{k: f[k] for k in M.FILE_KEYS} for f in local])
    merged = M.merge(remote, incoming)
    if remote is None or merged != remote:
        store.put(man_key, M.dumps(merged))
        back = store.get(man_key)
        if back is None or M.loads(back) != merged:
            raise RuntimeError(f"{man_key} did not read back as written")
    report.days_verified += 1
    log(f"OK {where}: {len(todo)} uploaded, {len(local)} held in R2")

    if int(day.get("age_days", 0)) <= prune_age:
        return
    verified = []
    for f in local:
        back = store.get(_key(ch, feed, date, f["name"]))
        if back is None:
            raise RuntimeError(f"{f['name']} missing from R2 at prune time; not pruning")
        verified.append({"name": f["name"], "sha256": M.sha256_bytes(back)})
    digest = M.day_digest(verified)
    if digest != day["digest"]:
        raise RuntimeError("R2's bytes do not match the local day; not pruning")
    ok, message = droplet.prune(ch, feed, date, digest)
    (report.pruned if ok else report.refused_prunes).append(f"{where}: {message}")
    log(message)
