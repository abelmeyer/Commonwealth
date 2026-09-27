"""The one door to Cloudflare R2, with the free tier enforced in our code (D-194).

Why this exists: Cloudflare has no hard spending cap on R2 — its budget alerts
only send an email. The operator will only put a card on file if the bucket
can never bill them, so the cap has to be ours. This module is the ONLY code
in the repository allowed to construct an S3/R2 client
(tests/tools/test_r2_single_door.py fails any other use), and every call it
makes passes the checks below first:

* **Storage** — the whole bucket may hold at most 8.0e9 bytes (decimal GB,
  under the 10 GB-month free tier). The total is counted from a full listing
  when the client opens, then kept as a running tally that knows each key's
  size, so overwriting a key counts the difference rather than the sum. An
  upload that would cross the cap raises `BudgetExceeded`; at 6.0e9 a loud
  warning fires.
* **Operations** — at most 500,000 Class A and 5,000,000 Class B per calendar
  month (half the free tier), tracked in `_budget/<YYYY-MM>.json` inside the
  bucket. The ledger is read when the client opens and written every 2,000
  operations and at close. Each mid-run write *reserves* the next 2,000
  operations of each class, so the ledger is always an upper bound: a run
  that crashes between writes overstates its count, never understates it.
  The ledger writes are themselves counted. A client refuses to open when the
  month is already at a cap.
* **Per run** — at most 25,000 Class A / 250,000 Class B. A caller may lower
  these, never raise them, and they are clipped to the month's remainder.
* **Uploads** — one PutObject of at most 100 MB, StorageClass='STANDARD' set
  explicitly (Infrequent Access has no free tier). There is no multipart path:
  this class never calls upload_file/upload_fileobj (the transfer manager is
  what switches to multipart silently), and a botocore hook refuses any
  operation outside the permitted list even on the raw client.
* **Classification** — every operation is looked up in `OPERATIONS` below
  (Class A / Class B / free, and whether we permit it). An operation missing
  from the table is refused, not guessed at.
* **Retries off** — botocore's automatic retries are disabled, because every
  retry is a billed request this module would not see. Each attempt is one
  counted operation; a caller that wants to retry calls again, through us.

Credentials come from the environment only — R2_ACCOUNT_ID, R2_ACCESS_KEY_ID,
R2_SECRET_ACCESS_KEY, R2_BUCKET (GitHub Actions secrets, D-191 §1) — and are
never printed, logged, or carried in exception text: every client error is
re-raised as `R2Error` with those values scrubbed and the original chain cut.

Every workflow holding the R2 secrets must declare `concurrency: group: r2`
(also enforced by the single-door test): the ledger and the storage tally are
read-modify-write, so two runs at once could both pass a cap check.

CLI (used by .github/workflows/r2-usage.yml):
    python3 -m tools.r2_budget usage
prints `R2 OK — 1.23 of 8.00 GB, A 1,234/500,000, B 5,678/5,000,000`; exits 0
with a plain message when the secrets are not set yet.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import sys
from typing import Any, Callable, Dict, Iterator, List, Optional

log = logging.getLogger("r2_budget")

# --- the caps (D-194 §2–3). Changing any of these is a decision entry. -------
BUCKET_CAP_BYTES = 8_000_000_000
BUCKET_WARN_BYTES = 6_000_000_000
MONTH_CAP_A = 500_000
MONTH_CAP_B = 5_000_000
RUN_CAP_A = 25_000
RUN_CAP_B = 250_000
MAX_PUT_BYTES = 100_000_000
FLUSH_EVERY = 2_000
STORAGE_CLASS = "STANDARD"
LEDGER_PREFIX = "_budget/"
LEDGER_SCHEMA = "r2-budget/v1"

A, B, FREE = "A", "B", "free"

# Every S3 operation we know how to bill, keyed by boto3 method name, with the
# wire name botocore reports to the hook. `permitted` is what this module will
# actually send. Anything absent from this table is refused outright.
OPERATIONS: Dict[str, Dict[str, Any]] = {
    # Class A
    "put_object":                {"wire": "PutObject",               "cls": A,    "permitted": True},
    "list_objects_v2":           {"wire": "ListObjectsV2",           "cls": A,    "permitted": True},
    "list_objects":              {"wire": "ListObjects",             "cls": A,    "permitted": False},
    "copy_object":               {"wire": "CopyObject",              "cls": A,    "permitted": False},
    "create_multipart_upload":   {"wire": "CreateMultipartUpload",   "cls": A,    "permitted": False},
    "upload_part":               {"wire": "UploadPart",              "cls": A,    "permitted": False},
    "upload_part_copy":          {"wire": "UploadPartCopy",          "cls": A,    "permitted": False},
    "complete_multipart_upload": {"wire": "CompleteMultipartUpload", "cls": A,    "permitted": False},
    "list_multipart_uploads":    {"wire": "ListMultipartUploads",    "cls": A,    "permitted": False},
    "list_parts":                {"wire": "ListParts",               "cls": A,    "permitted": False},
    "list_buckets":              {"wire": "ListBuckets",             "cls": A,    "permitted": False},
    "put_bucket_cors":           {"wire": "PutBucketCors",           "cls": A,    "permitted": False},
    "put_bucket_lifecycle_configuration":
                                 {"wire": "PutBucketLifecycleConfiguration", "cls": A, "permitted": False},
    # Class B
    "get_object":                {"wire": "GetObject",               "cls": B,    "permitted": True},
    "head_object":               {"wire": "HeadObject",              "cls": B,    "permitted": True},
    "head_bucket":               {"wire": "HeadBucket",              "cls": B,    "permitted": False},
    # Free
    "delete_object":             {"wire": "DeleteObject",            "cls": FREE, "permitted": True},
    "abort_multipart_upload":    {"wire": "AbortMultipartUpload",    "cls": FREE, "permitted": False},
}
_PERMITTED_WIRE = {v["wire"]: k for k, v in OPERATIONS.items() if v["permitted"]}

ENV_VARS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
_ACCOUNT_RE = re.compile(r"^[0-9a-f]{32}$")
_NOT_FOUND = {"404", "NoSuchKey", "NotFound"}


class R2Error(RuntimeError):
    """A call to R2 failed. The message is scrubbed of every credential."""


class BudgetExceeded(R2Error):
    """A cap would be crossed; the call was NOT made. The run must fail."""


class Refused(R2Error):
    """The operation or argument is outside what this door permits."""


class NotFound(R2Error):
    """The key does not exist."""


class R2NotConfigured(R2Error):
    """One or more R2_* environment variables are unset (names only, never values)."""


def _month(now: _dt.datetime) -> str:
    return now.astimezone(_dt.timezone.utc).strftime("%Y-%m")


def _utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _error_code(exc: BaseException) -> str:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        err = resp.get("Error") or {}
        code = err.get("Code")
        if code is not None:
            return str(code)
        status = (resp.get("ResponseMetadata") or {}).get("HTTPStatusCode")
        if status is not None:
            return str(status)
    return ""


def _loud_warning(msg: str) -> None:
    log.warning(msg)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::{msg}", flush=True)


def _make_boto3_client(account_id: str, access_key_id: str, secret: str):
    """The only place in the repository an S3 client is constructed (D-194 §1)."""
    import boto3  # requirements-r2.txt; imported lazily (D-088)
    from botocore.config import Config

    config = Config(
        region_name="auto",
        signature_version="s3v4",
        # Every retry is a billed request we would not see: one attempt only.
        retries={"total_max_attempts": 1, "mode": "standard"},
        s3={"addressing_style": "path"},
        # Only compute/validate checksums when an operation requires them, so
        # no extra headers ride along that R2 might treat differently.
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    )
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret,
        config=config,
    )


class BudgetedR2:
    """The budgeted R2 client. Use as a context manager so the ledger is closed:

        with BudgetedR2.from_env() as r2:
            r2.put_bytes("tape/v1/.../hist-0000.parquet", data)

    Construct with `from_env()` in production. The constructor takes an
    already-built `client` so tests can pass an in-memory fake; production code
    must not build its own (the single-door test forbids it).
    """

    def __init__(
        self,
        client: Any,
        bucket: str,
        *,
        max_class_a: int = RUN_CAP_A,
        max_class_b: int = RUN_CAP_B,
        read_only: bool = False,
        now: Callable[[], _dt.datetime] = _utcnow,
        secrets: tuple = (),
        run_label: str = "",
    ) -> None:
        if not isinstance(bucket, str) or not bucket:
            raise Refused("bucket name is empty")
        if not (0 <= max_class_a <= RUN_CAP_A):
            raise Refused(f"max_class_a must be within 0..{RUN_CAP_A:,} (got {max_class_a})")
        if not (0 <= max_class_b <= RUN_CAP_B):
            raise Refused(f"max_class_b must be within 0..{RUN_CAP_B:,} (got {max_class_b})")
        self._client = client
        self._bucket = bucket
        self._now = now
        self._read_only = read_only
        self._secrets = tuple(s for s in secrets if s)
        self._run_label = run_label or os.environ.get("GITHUB_RUN_ID", "")
        self._requested = {A: max_class_a, B: max_class_b}
        self._run = {A: 0, B: 0, FREE: 0}          # this run, all months
        self._month_run = {A: 0, B: 0, FREE: 0}    # this run, current month
        self._base = {A: 0, B: 0}                  # ledger as read (other runs)
        self._since_flush = 0
        self._month = ""
        self._ledger_exists = False
        self._sizes: Dict[str, int] = {}
        self._total = 0
        self._warned = False
        self._inflight: Optional[str] = None
        self._open = False
        self._closed = False
        self._install_hook()
        self._opening()

    # --- construction ------------------------------------------------------
    @classmethod
    def from_env(cls, **kwargs: Any) -> "BudgetedR2":
        missing = [name for name in ENV_VARS if not os.environ.get(name)]
        if missing:
            raise R2NotConfigured(
                ", ".join(missing) + " not set "
                "(GitHub Actions secrets, D-191 §1)")
        account, key_id, secret, bucket = (os.environ[n] for n in ENV_VARS)
        if not _ACCOUNT_RE.match(account):
            raise R2NotConfigured("R2_ACCOUNT_ID is not a 32-character hex account id")
        secrets = (account, key_id, secret)
        try:
            client = _make_boto3_client(account, key_id, secret)
        except ImportError:
            raise R2NotConfigured("boto3 is not installed (pip install -r requirements-r2.txt)") from None
        except Exception as exc:  # noqa: BLE001 — scrub whatever it says
            raise R2Error(_scrub(f"could not build the R2 client: {type(exc).__name__}: {exc}", secrets)) from None
        return cls(client, bucket, secrets=secrets, **kwargs)

    def __repr__(self) -> str:
        return f"BudgetedR2(bucket={self._bucket!r}, month={self._month!r})"

    def __enter__(self) -> "BudgetedR2":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _install_hook(self) -> None:
        """Second fence: refuse any operation on the raw client that did not
        come through `_call` (e.g. a multipart upload, a transfer manager)."""
        events = getattr(getattr(self._client, "meta", None), "events", None)
        if events is None or not hasattr(events, "register"):
            return

        def _gate(model: Any = None, **_: Any) -> None:
            name = getattr(model, "name", "")
            if name not in _PERMITTED_WIRE or self._inflight != _PERMITTED_WIRE[name]:
                raise Refused(f"{name or 'an operation'} was not issued through BudgetedR2 (D-194)")

        # `provide-client-params` is the first event of every API call — before
        # parameter validation, signing, or any handler (a stub, a plugin) that
        # could answer the call on the gate's behalf.
        getattr(events, "register_first", events.register)("provide-client-params.s3", _gate)

    # --- opening: ledger, caps, full listing ---------------------------------
    def _opening(self) -> None:
        self._load_month(_month(self._now()))
        if self._base[A] >= MONTH_CAP_A or self._base[B] >= MONTH_CAP_B:
            raise BudgetExceeded(
                f"R2 month {self._month} is already at its cap "
                f"(A {self._base[A]:,}/{MONTH_CAP_A:,}, B {self._base[B]:,}/{MONTH_CAP_B:,}); "
                "refusing to open until next month (D-194)")
        self._open = True
        for obj in self._list_all(""):
            self._sizes[obj["key"]] = obj["size"]
        self._total = sum(self._sizes.values())
        self._check_warn()
        # Register this run in the ledger before doing anything else, so even a
        # crash one call later leaves its reservation behind.
        self._flush(final=False)

    def _load_month(self, month: str) -> None:
        self._month = month
        self._month_run = {A: 0, B: 0, FREE: 0}
        key = self._ledger_key(month)
        self._inflight = "get_object"
        try:
            self._count("get_object", check=False)
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            raw = resp["Body"].read()
        except Exception as exc:  # noqa: BLE001
            if _error_code(exc) in _NOT_FOUND:
                self._base = {A: 0, B: 0}
                self._ledger_exists = False
                return
            raise self._wrap("get_object", key, exc) from None
        finally:
            self._inflight = None
        try:
            doc = json.loads(raw)
            base_a, base_b = int(doc["class_a"]), int(doc["class_b"])
            if doc.get("month") != month or base_a < 0 or base_b < 0:
                raise ValueError("wrong month or negative count")
        except Exception:  # noqa: BLE001
            # A ledger we cannot read is not a ledger that says "zero".
            raise BudgetExceeded(
                f"R2 budget ledger {key} is unreadable; refusing to guess the month's usage. "
                "Fix or delete it by hand after checking Cloudflare's dashboard.") from None
        self._base = {A: base_a, B: base_b}
        self._ledger_exists = True

    @staticmethod
    def _ledger_key(month: str) -> str:
        return f"{LEDGER_PREFIX}{month}.json"

    # --- the gate every call passes ----------------------------------------
    def _count(self, op: str, *, check: bool = True) -> str:
        spec = OPERATIONS.get(op)
        if spec is None:
            raise Refused(f"operation {op!r} is not in the R2 cost table; refused (D-194)")
        if not spec["permitted"]:
            raise Refused(f"operation {op!r} (Class {spec['cls']}) is not permitted through this door (D-194)")
        cls = spec["cls"]
        if check and cls in (A, B):
            month_cap = MONTH_CAP_A if cls == A else MONTH_CAP_B
            used = self._base[cls] + self._month_run[cls]
            if used + 1 > month_cap:
                raise BudgetExceeded(
                    f"R2 monthly Class {cls} cap reached ({used:,}/{month_cap:,} in {self._month}); "
                    f"{op} refused (D-194)")
            # The per-run cap; the monthly check above is what clips it to
            # the month's remainder.
            if self._run[cls] + 1 > self._requested[cls]:
                raise BudgetExceeded(
                    f"R2 per-run Class {cls} cap reached ({self._run[cls]:,}/{self._requested[cls]:,}); "
                    f"{op} refused (D-194)")
        self._run[cls] += 1
        self._month_run[cls] += 1
        self._since_flush += 1
        return cls

    def _call(self, op: str, **kwargs: Any) -> Any:
        if self._closed:
            raise Refused("this BudgetedR2 is closed")
        month = _month(self._now())
        if month != self._month:
            self._rollover(month)
        self._count(op)
        self._inflight = op
        try:
            return getattr(self._client, op)(Bucket=self._bucket, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if _error_code(exc) in _NOT_FOUND:
                raise NotFound(f"R2 {op}: {kwargs.get('Key', '')!r} not found") from None
            raise self._wrap(op, kwargs.get("Key", kwargs.get("Prefix", "")), exc) from None
        finally:
            self._inflight = None
            if self._since_flush >= FLUSH_EVERY and self._open:
                self._flush(final=False)

    def _rollover(self, month: str) -> None:
        """A run crossing a month boundary closes the old month's ledger
        exactly and opens the new one's (whose cap may already be reached)."""
        self._flush(final=True)
        self._load_month(month)
        if self._base[A] >= MONTH_CAP_A or self._base[B] >= MONTH_CAP_B:
            raise BudgetExceeded(f"R2 month {month} is already at its cap; refused (D-194)")
        self._flush(final=False)

    def _wrap(self, op: str, key: str, exc: BaseException) -> R2Error:
        text = f"R2 {op} failed for {key!r}: {type(exc).__name__}: {exc}"
        return R2Error(_scrub(text, self._secrets))

    # --- the ledger ----------------------------------------------------------
    def _flush(self, *, final: bool) -> None:
        """Write this month's ledger. Not refused by the caps (so a run can
        always record itself) but counted like any other PutObject."""
        key = self._ledger_key(self._month)
        # This write is itself one Class A op; count it before computing.
        self._count("put_object", check=False)
        reserve = 0 if final else FLUSH_EVERY
        doc = {
            "schema": LEDGER_SCHEMA,
            "month": self._month,
            "class_a": self._base[A] + self._month_run[A] + reserve,
            "class_b": self._base[B] + self._month_run[B] + reserve,
            "caps": {"class_a": MONTH_CAP_A, "class_b": MONTH_CAP_B, "bucket_bytes": BUCKET_CAP_BYTES},
            "reserved_ahead": reserve,
            "updated": self._now().astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_run": self._run_label,
        }
        body = (json.dumps(doc, sort_keys=True) + "\n").encode()
        self._inflight = "put_object"
        try:
            self._client.put_object(Bucket=self._bucket, Key=key, Body=body,
                                    StorageClass=STORAGE_CLASS, ContentType="application/json")
        except Exception as exc:  # noqa: BLE001
            raise self._wrap("put_object", key, exc) from None
        finally:
            self._inflight = None
        self._total += len(body) - self._sizes.get(key, 0)
        self._sizes[key] = len(body)
        self._ledger_exists = True
        self._since_flush = 0

    def close(self) -> None:
        """Write the exact count for this run. Safe to call twice."""
        if self._closed or not self._open:
            self._closed = True
            return
        try:
            if _month(self._now()) != self._month:
                self._rollover(_month(self._now()))
            self._flush(final=True)
        finally:
            self._closed = True

    # --- the API the tape pipelines use --------------------------------------
    def put_bytes(self, key: str, data: bytes) -> None:
        """One PutObject, STANDARD class, ≤ 100 MB, refused if the bucket
        would cross 8.0 GB (counting an overwrite as the size difference)."""
        self._writable(key)
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise Refused("put_bytes takes bytes")
        size = len(data)
        if size > MAX_PUT_BYTES:
            raise Refused(f"{key!r} is {size:,} bytes; one PutObject is at most {MAX_PUT_BYTES:,} "
                          "(split it upstream — no multipart, D-194 §3)")
        new_total = self._total - self._sizes.get(key, 0) + size
        if new_total > BUCKET_CAP_BYTES:
            raise BudgetExceeded(
                f"R2 bucket cap: uploading {key!r} ({size:,} bytes) would take the bucket to "
                f"{new_total / 1e9:.3f} GB, over the {BUCKET_CAP_BYTES / 1e9:.2f} GB cap; refused (D-194)")
        self._call("put_object", Key=key, Body=bytes(data), StorageClass=STORAGE_CLASS)
        self._sizes[key] = size
        self._total = new_total
        self._check_warn()

    def get_bytes(self, key: str) -> bytes:
        """The object's bytes; raises NotFound if absent."""
        self._key_ok(key)
        return self._call("get_object", Key=key)["Body"].read()

    def head(self, key: str) -> Optional[Dict[str, Any]]:
        """{'key', 'size', 'etag'} or None if absent."""
        self._key_ok(key)
        try:
            resp = self._call("head_object", Key=key)
        except NotFound:
            return None
        return {"key": key, "size": int(resp.get("ContentLength", 0)), "etag": resp.get("ETag", "")}

    def list(self, prefix: str) -> List[Dict[str, Any]]:
        """Every object under `prefix` as {'key', 'size'}; each page is one
        counted Class A operation."""
        if not isinstance(prefix, str):
            raise Refused("prefix must be a string")
        return list(self._list_all(prefix))

    def delete(self, key: str) -> None:
        self._writable(key)
        try:
            self._call("delete_object", Key=key)
        except NotFound:
            pass
        self._total -= self._sizes.pop(key, 0)

    # --- reporting -----------------------------------------------------------
    def usage(self) -> Dict[str, Any]:
        """Where the bucket and this month stand, including this run's ops.
        Ledger reservations are excluded: this is the exact count so far."""
        return {
            "month": self._month,
            "bytes": self._total,
            "objects": len(self._sizes),
            "class_a": self._base[A] + self._month_run[A],
            "class_b": self._base[B] + self._month_run[B],
            "run": dict(self._run),
        }

    # --- helpers -------------------------------------------------------------
    def _list_all(self, prefix: str) -> Iterator[Dict[str, Any]]:
        token: Optional[str] = None
        while True:
            kwargs: Dict[str, Any] = {"Prefix": prefix, "MaxKeys": 1000}
            if token:
                kwargs["ContinuationToken"] = token
            page = self._call("list_objects_v2", **kwargs)
            for obj in page.get("Contents", []) or []:
                yield {"key": obj["Key"], "size": int(obj["Size"])}
            if not page.get("IsTruncated"):
                return
            token = page.get("NextContinuationToken")
            if not token:
                raise R2Error("R2 listing said truncated but gave no continuation token")

    @staticmethod
    def _key_ok(key: str) -> None:
        if not isinstance(key, str) or not key or key.startswith("/") or len(key.encode()) > 1024:
            raise Refused(f"bad object key {key!r}")

    def _writable(self, key: str) -> None:
        self._key_ok(key)
        if self._read_only:
            raise Refused("this BudgetedR2 was opened read-only")
        if key.startswith(LEDGER_PREFIX):
            raise Refused(f"{LEDGER_PREFIX} is the budget ledger's; nothing else writes there")

    def _check_warn(self) -> None:
        if self._total >= BUCKET_WARN_BYTES and not self._warned:
            self._warned = True
            _loud_warning(
                f"R2 WARNING: bucket holds {self._total / 1e9:.2f} GB of the "
                f"{BUCKET_CAP_BYTES / 1e9:.2f} GB cap — uploads stop at the cap (D-194)")


def _scrub(text: str, secrets: tuple) -> str:
    for s in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(s, "***")
    return text


# --- CLI ----------------------------------------------------------------------
def verdict(u: Dict[str, Any]) -> str:
    gb = u["bytes"] / 1e9
    word = "OK" if u["bytes"] < BUCKET_WARN_BYTES else "WARN"
    return (f"R2 {word} — {gb:.2f} of {BUCKET_CAP_BYTES / 1e9:.2f} GB, "
            f"A {u['class_a']:,}/{MONTH_CAP_A:,}, B {u['class_b']:,}/{MONTH_CAP_B:,}")


def _usage_cli() -> int:
    try:
        with BudgetedR2.from_env(read_only=True, max_class_a=2_000, max_class_b=100) as r2:
            pass
        u = r2.usage()
    except R2NotConfigured as exc:
        print(f"R2 not configured yet — {exc}. Nothing to report; this is expected until the "
              "operator adds the secrets (docs/runbook.md, 'Cloudflare R2 stays free').")
        return 0
    except BudgetExceeded as exc:
        print(f"R2 STOP — {exc}")
        return 1
    except R2Error as exc:
        print(f"R2 ERROR — {exc}")
        return 1
    lines = [
        verdict(u),
        f"objects: {u['objects']:,}  month: {u['month']}  "
        f"(this report used A {u['run'][A]}, B {u['run'][B]})",
    ]
    for line in lines:
        print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    if u["bytes"] >= BUCKET_WARN_BYTES:
        _loud_warning(lines[0])
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if argv != ["usage"]:
        print("usage: python3 -m tools.r2_budget usage")
        return 64
    return _usage_cli()


if __name__ == "__main__":
    sys.exit(main())
