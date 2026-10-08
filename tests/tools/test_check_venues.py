"""tools/check_venues.py over an injected fetch -- no network."""
import json

import pytest

from tools import check_venues as V


def _ok_body(venue):
    return {
        "kraken": {"error": [], "result": {"unixtime": 1}},
        "bybit": {"retCode": 0, "retMsg": "OK", "result": {}},
        "deribit": {"jsonrpc": "2.0", "result": 1},
    }[venue]


def _fetch_from(table):
    def fetch(url, timeout):
        outcome = table(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    return fetch


def test_all_reachable_exits_zero(capsys):
    def table(url):
        venue = next(p.venue for p in V.PROBES if p.url == url)
        return 200, json.dumps(_ok_body(venue)).encode()
    assert V.main(_fetch_from(table)) == 0
    out = capsys.readouterr().out
    assert out.count(" OK HTTP 200") == len(V.PROBES)
    assert "venues: ALL REACHABLE" in out


def test_a_geo_block_is_reported_and_exits_one(capsys):
    def table(url):
        if "bybit" in url:
            return 403, b"<html>The request could not be satisfied (CloudFront)</html>"
        venue = next(p.venue for p in V.PROBES if p.url == url)
        return 200, json.dumps(_ok_body(venue)).encode()
    assert V.main(_fetch_from(table)) == 1
    out = capsys.readouterr().out
    assert "bybit    time     FAIL HTTP 403" in out
    assert "venues: NOT ALL REACHABLE" in out


def test_a_transport_failure_is_unreachable_not_a_crash():
    ok, line = V.check(V.PROBES[0], _fetch_from(lambda url: OSError("connect_rejected")))
    assert not ok and line.startswith("UNREACHABLE OSError")


@pytest.mark.parametrize(
    "venue,payload",
    [
        ("kraken", {"error": ["EGeneral:Unknown"], "result": {}}),
        ("bybit", {"retCode": 10001, "retMsg": "params error"}),
        ("deribit", {"error": {"code": 10028, "message": "too_many_requests"}}),
    ],
)
def test_an_in_band_venue_error_is_a_failure(venue, payload):
    probe = next(p for p in V.PROBES if p.venue == venue)
    ok, line = V.check(probe, _fetch_from(lambda url: (200, json.dumps(payload).encode())))
    assert not ok and "venue error" in line


def test_probes_are_public_reads_with_no_credentials():
    for probe in V.PROBES:
        assert probe.url.startswith("https://")
        assert "key" not in probe.url.lower() and "sign" not in probe.url.lower()
