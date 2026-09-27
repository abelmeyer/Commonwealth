"""The real boto3 client that tools/r2_budget.py builds — D-194.

No network: botocore's Stubber answers every call. Skips cleanly when boto3 is
not installed (D-088; it lives in requirements-r2.txt, not in CI's dev set).
"""
from __future__ import annotations

import datetime as dt

import pytest

pytest.importorskip("boto3", reason="boto3 is R2's client dep — requirements-r2.txt")
from botocore.stub import ANY, Stubber  # noqa: E402

from tools import r2_budget as rb  # noqa: E402

ACCOUNT = "0123456789abcdef0123456789abcdef"
KEY_ID = "AKIDSECRETKEYID123"
SECRET = "sEcReT/very+secret+value"
NOW = dt.datetime(2026, 9, 27, 12, tzinfo=dt.timezone.utc)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("R2_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("R2_ACCESS_KEY_ID", KEY_ID)
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", SECRET)
    monkeypatch.setenv("R2_BUCKET", "tape")


@pytest.fixture
def stubbed(monkeypatch, env):
    """from_env() with the real client, a Stubber queued for the open sequence."""
    holder = {}
    real = rb._make_boto3_client

    def make(*args):
        client = real(*args)
        stub = Stubber(client)
        stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
        stub.add_response("list_objects_v2", {"IsTruncated": False, "KeyCount": 0},
                          {"Bucket": "tape", "Prefix": "", "MaxKeys": 1000})
        stub.add_response("put_object", {}, {"Bucket": "tape", "Key": "_budget/2026-09.json",
                                             "Body": ANY, "StorageClass": "STANDARD",
                                             "ContentType": "application/json"})
        stub.activate()
        holder["client"], holder["stub"] = client, stub
        return client

    monkeypatch.setattr(rb, "_make_boto3_client", make)
    r2 = rb.BudgetedR2.from_env(now=lambda: NOW)
    return r2, holder["client"], holder["stub"]


def test_client_points_at_r2_with_retries_off(env):
    client = rb._make_boto3_client(ACCOUNT, KEY_ID, SECRET)
    assert client.meta.endpoint_url == f"https://{ACCOUNT}.r2.cloudflarestorage.com"
    assert client.meta.config.retries["total_max_attempts"] == 1
    assert client.meta.region_name == "auto"


def test_open_and_put_go_through_the_hook(stubbed):
    r2, client, stub = stubbed
    stub.add_response("put_object", {}, {"Bucket": "tape", "Key": "tape/v1/a", "Body": b"abc",
                                         "StorageClass": "STANDARD"})
    r2.put_bytes("tape/v1/a", b"abc")
    stub.assert_no_pending_responses()


@pytest.mark.parametrize("call", [
    lambda c: c.create_multipart_upload(Bucket="tape", Key="k"),
    lambda c: c.put_object(Bucket="tape", Key="k", Body=b"x"),
    lambda c: c.list_buckets(),
])
def test_the_raw_client_refuses_calls_that_bypass_the_guard(stubbed, call):
    r2, client, stub = stubbed
    with pytest.raises(rb.Refused, match="not issued through BudgetedR2"):
        call(client)


def test_the_transfer_manager_cannot_multipart_either(stubbed, tmp_path):
    r2, client, stub = stubbed
    f = tmp_path / "big.bin"
    f.write_bytes(b"\0" * (9 * 1024 * 1024))
    with pytest.raises(Exception) as info:
        client.upload_file(str(f), "tape", "big.bin")
    assert "not issued through BudgetedR2" in str(info.value) or isinstance(info.value, rb.Refused)


def test_auth_failure_text_is_scrubbed(stubbed):
    r2, client, stub = stubbed
    stub.add_client_error("get_object", service_error_code="InvalidAccessKeyId",
                          service_message=f"The key {KEY_ID} for {ACCOUNT} with {SECRET} is wrong",
                          http_status_code=403)
    with pytest.raises(rb.R2Error) as info:
        r2.get_bytes("tape/v1/a")
    for s in (ACCOUNT, KEY_ID, SECRET):
        assert s not in str(info.value)
    assert repr(r2).count("tape") == 1 and SECRET not in repr(r2)
