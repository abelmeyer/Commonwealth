"""tools/r2_budget.py against an in-memory fake S3 (no network, no boto3) — D-194.

The fake mirrors only what BudgetedR2 calls. Every public method also records
the call, so the tests can assert on exactly what would have been billed.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import logging

import pytest

from tools import r2_budget as rb
from tools.r2_budget import BudgetedR2, BudgetExceeded, NotFound, R2Error, Refused

ACCOUNT = "0123456789abcdef0123456789abcdef"
KEY_ID = "AKIDSECRETKEYID123"
SECRET = "sEcReT/very+secret+value"


class FakeClientError(Exception):
    def __init__(self, code, message="error"):
        super().__init__(f"An error occurred ({code}): {message}")
        self.response = {"Error": {"Code": code, "Message": message}}


class FakeS3:
    def __init__(self, objects=None, page_size=1000):
        self.objects = dict(objects or {})
        self.calls = []
        self.page_size = page_size
        self.fail_next = None

    def _rec(self, op, kw):
        self.calls.append((op, kw))
        if self.fail_next is not None:
            exc, self.fail_next = self.fail_next, None
            raise exc

    def put_object(self, **kw):
        self._rec("put_object", kw)
        self.objects[kw["Key"]] = bytes(kw["Body"])
        return {"ETag": '"x"'}

    def get_object(self, **kw):
        self._rec("get_object", kw)
        if kw["Key"] not in self.objects:
            raise FakeClientError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[kw["Key"]])}

    def head_object(self, **kw):
        self._rec("head_object", kw)
        if kw["Key"] not in self.objects:
            raise FakeClientError("404")
        return {"ContentLength": len(self.objects[kw["Key"]]), "ETag": '"x"'}

    def delete_object(self, **kw):
        self._rec("delete_object", kw)
        self.objects.pop(kw["Key"], None)
        return {}

    def list_objects_v2(self, **kw):
        self._rec("list_objects_v2", kw)
        keys = sorted(k for k in self.objects if k.startswith(kw.get("Prefix", "")))
        start = int(kw.get("ContinuationToken") or 0)
        size = min(self.page_size, kw.get("MaxKeys", 1000))
        page = keys[start:start + size]
        out = {"Contents": [{"Key": k, "Size": len(self.objects[k])} for k in page],
               "IsTruncated": start + size < len(keys)}
        if out["IsTruncated"]:
            out["NextContinuationToken"] = str(start + size)
        return out

    def count(self, op):
        return sum(1 for c, _ in self.calls if c == op)


class Clock:
    def __init__(self, t=dt.datetime(2026, 9, 27, 12, tzinfo=dt.timezone.utc)):
        self.t = t

    def __call__(self):
        return self.t


def ledger(fake, month="2026-09"):
    return json.loads(fake.objects[f"_budget/{month}.json"])


def seed_ledger(fake, a, b, month="2026-09"):
    fake.objects[f"_budget/{month}.json"] = json.dumps(
        {"schema": "r2-budget/v1", "month": month, "class_a": a, "class_b": b}).encode()


def opened(fake=None, **kw):
    fake = fake if fake is not None else FakeS3()
    kw.setdefault("now", Clock())
    return fake, BudgetedR2(fake, "tape", **kw)


# --- storage cap ---------------------------------------------------------------
def big(n):
    return b"\0" * n


def test_listing_at_open_counts_the_whole_bucket(monkeypatch):
    fake = FakeS3({"other/a": big(10), "tape/v1/x": big(20)}, page_size=1)
    _, r2 = opened(fake)
    u = r2.usage()
    assert u["objects"] == 3  # two objects + the ledger written at open
    assert u["bytes"] == 30 + len(fake.objects["_budget/2026-09.json"])
    # three pages at page_size=1 for two objects -> 2 list calls (third empty never asked)
    assert fake.count("list_objects_v2") == 2


def test_upload_exactly_at_the_cap_passes_and_one_byte_more_is_refused(monkeypatch):
    monkeypatch.setattr(rb, "BUCKET_CAP_BYTES", 1_000)
    monkeypatch.setattr(rb, "BUCKET_WARN_BYTES", 10_000)
    fake, r2 = opened()
    room = 1_000 - r2.usage()["bytes"]
    r2.put_bytes("tape/a", big(room))
    assert r2.usage()["bytes"] == 1_000
    puts = fake.count("put_object")
    with pytest.raises(BudgetExceeded, match="bucket cap"):
        r2.put_bytes("tape/b", b"x")
    assert fake.count("put_object") == puts  # refused before the call
    assert "tape/b" not in fake.objects


def test_overwrite_counts_the_difference_not_the_sum(monkeypatch):
    monkeypatch.setattr(rb, "BUCKET_CAP_BYTES", 1_000)
    monkeypatch.setattr(rb, "BUCKET_WARN_BYTES", 10_000)
    fake, r2 = opened(FakeS3({"tape/a": big(600)}))
    before = r2.usage()["bytes"]
    r2.put_bytes("tape/a", big(700))            # 600 -> 700: +100, fits
    assert r2.usage()["bytes"] == before + 100
    r2.put_bytes("tape/a", big(100))            # shrink
    assert r2.usage()["bytes"] == before - 500
    with pytest.raises(BudgetExceeded):
        r2.put_bytes("tape/b", big(1_000 - r2.usage()["bytes"] + 1))


def test_delete_frees_room_and_is_not_billed(monkeypatch):
    fake, r2 = opened(FakeS3({"tape/a": big(50)}))
    before = r2.usage()
    r2.delete("tape/a")
    after = r2.usage()
    assert after["bytes"] == before["bytes"] - 50
    assert (after["class_a"], after["class_b"]) == (before["class_a"], before["class_b"])
    assert after["run"]["free"] == 1


def test_warning_fires_once_at_the_threshold(monkeypatch, caplog):
    fake, r2 = opened()
    monkeypatch.setattr(rb, "BUCKET_WARN_BYTES", r2.usage()["bytes"] + 500)
    with caplog.at_level(logging.WARNING, logger="r2_budget"):
        r2.put_bytes("tape/a", big(400))
        assert not [r for r in caplog.records if "R2 WARNING" in r.message]
        r2.put_bytes("tape/b", big(200))
        r2.put_bytes("tape/c", big(10))
    warnings = [r for r in caplog.records if "R2 WARNING" in r.message]
    assert len(warnings) == 1


def test_warning_at_open_when_already_over(monkeypatch, caplog):
    monkeypatch.setattr(rb, "BUCKET_WARN_BYTES", 5)
    with caplog.at_level(logging.WARNING, logger="r2_budget"):
        opened(FakeS3({"tape/a": big(10)}))
    assert any("R2 WARNING" in r.message for r in caplog.records)


# --- uploads: single PUT, STANDARD, size limit -----------------------------------
def test_every_put_is_single_standard_and_nothing_multipart():
    fake, r2 = opened()
    r2.put_bytes("tape/a", b"abc")
    r2.close()
    puts = [kw for op, kw in fake.calls if op == "put_object"]
    assert puts and all(kw["StorageClass"] == "STANDARD" for kw in puts)
    assert {op for op, _ in fake.calls} <= {"get_object", "list_objects_v2", "put_object"}


def test_oversize_put_is_refused_before_any_call(monkeypatch):
    monkeypatch.setattr(rb, "MAX_PUT_BYTES", 10)
    fake, r2 = opened()
    n = len(fake.calls)
    with pytest.raises(Refused, match="no multipart"):
        r2.put_bytes("tape/a", big(11))
    assert len(fake.calls) == n


@pytest.mark.parametrize("op", ["create_multipart_upload", "upload_part", "complete_multipart_upload",
                                "copy_object", "list_objects", "abort_multipart_upload", "head_bucket"])
def test_known_but_unpermitted_operations_are_refused(op):
    fake, r2 = opened()
    n = len(fake.calls)
    with pytest.raises(Refused, match="not permitted"):
        r2._call(op, Key="k")
    assert len(fake.calls) == n


def test_unknown_operation_is_refused():
    fake, r2 = opened()
    with pytest.raises(Refused, match="not in the R2 cost table"):
        r2._call("delete_objects", Delete={})


def test_cost_table_classes_match_cloudflare():
    cls = {k: v["cls"] for k, v in rb.OPERATIONS.items()}
    for op in ("put_object", "list_objects_v2", "copy_object", "create_multipart_upload",
               "upload_part", "complete_multipart_upload", "list_multipart_uploads", "list_parts"):
        assert cls[op] == "A", op
    for op in ("get_object", "head_object", "head_bucket"):
        assert cls[op] == "B", op
    assert cls["delete_object"] == cls["abort_multipart_upload"] == "free"
    permitted = {k for k, v in rb.OPERATIONS.items() if v["permitted"]}
    assert permitted == {"put_object", "get_object", "head_object", "list_objects_v2", "delete_object"}


def test_the_ledger_prefix_is_not_writable_and_read_only_refuses_writes():
    fake, r2 = opened()
    with pytest.raises(Refused):
        r2.put_bytes("_budget/2026-09.json", b"{}")
    with pytest.raises(Refused):
        r2.delete("_budget/2026-09.json")
    _, ro = opened(FakeS3(), read_only=True)
    with pytest.raises(Refused, match="read-only"):
        ro.put_bytes("tape/a", b"x")


# --- operation caps ---------------------------------------------------------------
def test_per_run_caps_cannot_be_raised():
    with pytest.raises(Refused):
        opened(max_class_a=rb.RUN_CAP_A + 1)
    with pytest.raises(Refused):
        opened(max_class_b=rb.RUN_CAP_B + 1)


def test_per_run_class_b_cap_refuses_at_the_boundary():
    fake, r2 = opened(FakeS3({"tape/a": b"x"}), max_class_b=5)
    used = r2.usage()["run"]["B"]  # the ledger read at open
    for _ in range(5 - used):
        r2.get_bytes("tape/a")
    n = fake.count("get_object")
    with pytest.raises(BudgetExceeded, match="per-run Class B"):
        r2.get_bytes("tape/a")
    assert fake.count("get_object") == n


def test_per_run_class_a_cap_refuses_at_the_boundary():
    fake, r2 = opened(max_class_a=6)
    while r2.usage()["run"]["A"] < 6:
        r2.put_bytes("tape/a", b"x")
    with pytest.raises(BudgetExceeded, match="per-run Class A"):
        r2.put_bytes("tape/a", b"x")
    r2.close()  # the closing ledger write is never refused
    assert ledger(fake)["class_a"] == 7


def test_monthly_cap_clips_the_run_to_the_remainder():
    fake = FakeS3({"tape/a": b"x"})
    seed_ledger(fake, a=0, b=rb.MONTH_CAP_B - 4)
    _, r2 = opened(fake)
    # open used 1 B (ledger read); 3 more fit
    for _ in range(3):
        r2.get_bytes("tape/a")
    with pytest.raises(BudgetExceeded, match="monthly Class B"):
        r2.get_bytes("tape/a")


def test_refuses_to_open_when_the_month_is_at_a_cap():
    fake = FakeS3()
    seed_ledger(fake, a=rb.MONTH_CAP_A, b=0)
    with pytest.raises(BudgetExceeded, match="already at its cap"):
        opened(fake)
    assert fake.count("put_object") == 0 and fake.count("list_objects_v2") == 0


def test_an_unreadable_ledger_refuses_rather_than_reads_as_zero():
    fake = FakeS3({"_budget/2026-09.json": b"not json"})
    with pytest.raises(BudgetExceeded, match="unreadable"):
        opened(fake)


# --- the ledger: flush, reservation, crash, rollover -----------------------------
def test_ledger_written_at_open_with_a_reservation_and_exact_at_close():
    fake, r2 = opened()
    at_open = ledger(fake)
    assert at_open["reserved_ahead"] == rb.FLUSH_EVERY
    assert at_open["class_a"] >= rb.FLUSH_EVERY
    r2.put_bytes("tape/a", b"x")
    r2.close()
    final = ledger(fake)
    assert final["reserved_ahead"] == 0
    # get(ledger)=1 B; list=1 A; flush at open=1 A; put=1 A; flush at close=1 A
    assert (final["class_a"], final["class_b"]) == (4, 1)
    assert r2.usage()["class_a"] == 4


def test_flush_every_n_operations(monkeypatch):
    monkeypatch.setattr(rb, "FLUSH_EVERY", 10)
    fake, r2 = opened(FakeS3({"tape/a": b"x"}))
    flushes = lambda: sum(1 for op, kw in fake.calls if op == "put_object" and kw["Key"].startswith("_budget/"))
    start = flushes()
    for _ in range(25):
        r2.get_bytes("tape/a")
    assert flushes() - start == 2  # at ops 10 and 20 (each flush resets the count)


def test_a_crashed_run_never_understates_its_count(monkeypatch):
    monkeypatch.setattr(rb, "FLUSH_EVERY", 10)
    fake, r2 = opened(FakeS3({"tape/a": b"x"}))
    for i in range(37):
        r2.get_bytes("tape/a")
        true_b = r2.usage()["class_b"]
        true_a = r2.usage()["class_a"]
        # "crash" here: whatever the ledger holds must be >= the true count
        assert ledger(fake)["class_b"] >= true_b, i
        assert ledger(fake)["class_a"] >= true_a, i
    # no close(): the next run starts from the reserved (over-) count
    _, nxt = opened(fake)
    assert nxt.usage()["class_b"] >= 37 + 1


def test_the_next_run_adds_to_the_previous_one():
    fake, r1 = opened(FakeS3({"tape/a": b"x"}))
    r1.get_bytes("tape/a")
    r1.close()
    first = ledger(fake)
    with BudgetedR2(fake, "tape", now=Clock()) as r2:
        r2.get_bytes("tape/a")
    second = ledger(fake)
    assert second["class_b"] == first["class_b"] + 2  # ledger read + get
    assert second["class_a"] == first["class_a"] + 3  # list + two flushes


def test_month_rollover_closes_the_old_ledger_and_opens_a_new_one():
    clock = Clock(dt.datetime(2026, 9, 30, 23, 59, tzinfo=dt.timezone.utc))
    fake = FakeS3({"tape/a": b"x"})
    r2 = BudgetedR2(fake, "tape", now=clock)
    r2.get_bytes("tape/a")
    clock.t = dt.datetime(2026, 10, 1, 0, 1, tzinfo=dt.timezone.utc)
    r2.get_bytes("tape/a")
    r2.close()
    sept, octo = ledger(fake, "2026-09"), ledger(fake, "2026-10")
    assert sept["reserved_ahead"] == 0 and octo["reserved_ahead"] == 0
    assert sept["class_b"] == 2          # ledger read + one get
    assert octo["class_b"] == 2          # new ledger read (not found) + one get
    assert r2.usage()["month"] == "2026-10"
    assert r2.usage()["run"]["B"] == 4


def test_rollover_into_a_month_already_at_cap_refuses():
    clock = Clock(dt.datetime(2026, 9, 30, 23, 59, tzinfo=dt.timezone.utc))
    fake = FakeS3({"tape/a": b"x"})
    seed_ledger(fake, a=0, b=rb.MONTH_CAP_B, month="2026-10")
    r2 = BudgetedR2(fake, "tape", now=clock)
    clock.t = dt.datetime(2026, 10, 1, 0, 1, tzinfo=dt.timezone.utc)
    with pytest.raises(BudgetExceeded):
        r2.get_bytes("tape/a")


# --- API ---------------------------------------------------------------------------
def test_round_trip_head_list_and_not_found():
    fake, r2 = opened(FakeS3(page_size=2))
    for i in range(5):
        r2.put_bytes(f"tape/v1/x/{i}", bytes([i]) * (i + 1))
    assert r2.get_bytes("tape/v1/x/3") == b"\3" * 4
    assert r2.head("tape/v1/x/4") == {"key": "tape/v1/x/4", "size": 5, "etag": '"x"'}
    assert r2.head("tape/nope") is None
    with pytest.raises(NotFound):
        r2.get_bytes("tape/nope")
    lists_before = fake.count("list_objects_v2")
    listed = r2.list("tape/v1/")
    assert [o["key"] for o in listed] == [f"tape/v1/x/{i}" for i in range(5)]
    assert fake.count("list_objects_v2") - lists_before == 3  # every page counted


def test_closed_client_refuses():
    fake, r2 = opened()
    r2.close()
    r2.close()
    with pytest.raises(Refused):
        r2.get_bytes("tape/a")


# --- secrets -----------------------------------------------------------------------
def test_secrets_never_reach_exception_text_or_logs(caplog):
    fake = FakeS3()
    with caplog.at_level(logging.DEBUG):
        r2 = BudgetedR2(fake, "tape", now=Clock(), secrets=(ACCOUNT, KEY_ID, SECRET))
        fake.fail_next = FakeClientError(
            "InvalidAccessKeyId", f"key {KEY_ID} secret {SECRET} at https://{ACCOUNT}.r2.cloudflarestorage.com")
        with pytest.raises(R2Error) as info:
            r2.put_bytes("tape/a", b"x")
    err = info.value
    text = str(err) + repr(err)
    for s in (ACCOUNT, KEY_ID, SECRET):
        assert s not in text
        assert s not in caplog.text
        assert s not in repr(r2)
    assert "***" in str(err)
    assert err.__cause__ is None and err.__suppress_context__


def test_from_env_names_missing_variables_without_values(monkeypatch):
    for name in rb.ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", SECRET)
    with pytest.raises(rb.R2NotConfigured) as info:
        BudgetedR2.from_env()
    msg = str(info.value)
    assert "R2_ACCOUNT_ID" in msg and "R2_BUCKET" in msg
    assert "R2_SECRET_ACCESS_KEY" not in msg and SECRET not in msg


def test_from_env_rejects_a_malformed_account_id_without_echoing_it(monkeypatch):
    monkeypatch.setenv("R2_ACCOUNT_ID", "evil.example.com/x")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", KEY_ID)
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", SECRET)
    monkeypatch.setenv("R2_BUCKET", "tape")
    with pytest.raises(rb.R2NotConfigured) as info:
        BudgetedR2.from_env()
    assert "evil" not in str(info.value)


# --- the usage CLI -------------------------------------------------------------------
def test_usage_cli_without_secrets_exits_zero_with_a_plain_message(monkeypatch, capsys):
    for name in rb.ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    assert rb.main(["usage"]) == 0
    out = capsys.readouterr()
    assert "R2 not configured yet" in out.out
    assert "Traceback" not in out.out + out.err


def test_usage_cli_reports_through_the_guard(monkeypatch, capsys, tmp_path):
    fake = FakeS3({"tape/a": big(1_230_000_000 // 1000)})
    monkeypatch.setattr(BudgetedR2, "from_env",
                        classmethod(lambda cls, **kw: cls(fake, "tape", now=Clock(), **kw)))
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert rb.main(["usage"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("R2 OK — 0.00 of 8.00 GB, A 3/500,000, B 1/5,000,000")
    assert "objects: 2" in out
    assert summary.read_text().startswith("R2 OK")


def test_usage_cli_at_cap_exits_one(monkeypatch, capsys):
    fake = FakeS3()
    seed_ledger(fake, a=rb.MONTH_CAP_A, b=0)
    monkeypatch.setattr(BudgetedR2, "from_env",
                        classmethod(lambda cls, **kw: cls(fake, "tape", now=Clock(), **kw)))
    assert rb.main(["usage"]) == 1
    assert capsys.readouterr().out.startswith("R2 STOP")


def test_verdict_format():
    u = {"bytes": 1_230_000_000, "class_a": 1234, "class_b": 5678}
    assert rb.verdict(u) == "R2 OK — 1.23 of 8.00 GB, A 1,234/500,000, B 5,678/5,000,000"
    assert rb.verdict({**u, "bytes": 6_000_000_000}).startswith("R2 WARN")
