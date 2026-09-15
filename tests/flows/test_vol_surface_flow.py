"""flows.vol_surface_flow.run_once over a fake Deribit transport — no network.

Reuses tests/options_lab/fixtures/deribit/ (generated from known SVI params)
for both BTC and ETH. Covers the honest-empty contract end to end: a currency
whose fetch raises is recorded FAILED with the reason, never as an empty or
partial surface; and refitting the same fixture twice is byte-identical.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

from flows.vol_surface_flow import run_once

FIXTURES = Path(__file__).parent.parent / "options_lab" / "fixtures" / "deribit"
NOW = datetime(2026, 9, 15, 0, 0, 0, tzinfo=timezone.utc)


def _load(name: str):
    with open(FIXTURES / f"{name}.json") as fh:
        return json.load(fh)


def _envelope(result):
    return {"jsonrpc": "2.0", "result": result}


class FakeFetch:
    """Serves BTC + ETH fixtures for both endpoints; a currency listed in
    ``fail_currencies`` raises instead, simulating a Deribit outage for it.
    """

    def __init__(self, fail_currencies=()) -> None:
        self.fail_currencies = set(fail_currencies)
        self.calls: "list[str]" = []
        self._data = {
            ("BTC", "get_instruments"): _load("btc_instruments"),
            ("BTC", "get_book_summary_by_currency"): _load("btc_book_summary"),
            ("ETH", "get_instruments"): _load("eth_instruments"),
            ("ETH", "get_book_summary_by_currency"): _load("eth_book_summary"),
        }

    def __call__(self, url: str, timeout: float):
        self.calls.append(url)
        currency = "BTC" if "currency=BTC" in url else "ETH"
        if currency in self.fail_currencies:
            raise RuntimeError(f"simulated Deribit outage for {currency}")
        method = "get_instruments" if "get_instruments" in url else "get_book_summary_by_currency"
        return _envelope(self._data[(currency, method)])


@pytest.fixture(autouse=True)
def _quiet_pacing(monkeypatch):
    # The default config paces requests by 0.2s; tests don't need real network
    # etiquette, just deterministic behaviour, so zero the floor via env.
    monkeypatch.setenv("VOLSURF_MIN_REQUEST_INTERVAL", "0")


def test_run_once_fits_both_currencies_and_writes_records(tmp_path):
    fetch = FakeFetch()
    report = run_once(fetch, now=NOW, out_dir=tmp_path)

    assert report["ok"] is True
    assert report["date"] == "2026-09-15"
    assert {r["currency"] for r in report["results"]} == {"BTC", "ETH"}
    for result in report["results"]:
        assert result["status"] == "OK"
        assert len(result["slices"]) == 2
        assert result["arbitrage"]["is_arbitrage_free"] is True
        for slice_record in result["slices"]:
            assert slice_record["vol_rmse"] < 1e-6

    btc_path = tmp_path / "BTC" / "2026-09-15.json"
    eth_path = tmp_path / "ETH" / "2026-09-15.json"
    assert btc_path.exists()
    assert eth_path.exists()
    on_disk = json.loads(btc_path.read_text())
    assert on_disk["status"] == "OK"
    assert on_disk["date"] == "2026-09-15"


def test_journal_gets_one_appended_line_per_currency(tmp_path):
    fetch = FakeFetch()
    run_once(fetch, now=NOW, out_dir=tmp_path)

    journal_path = tmp_path / "journal.jsonl"
    lines = journal_path.read_text().strip().splitlines()
    assert len(lines) == 2
    records = [json.loads(line) for line in lines]
    assert {r["currency"] for r in records} == {"BTC", "ETH"}
    assert all(r["status"] == "OK" for r in records)


def test_journal_is_append_only_across_runs(tmp_path):
    fetch = FakeFetch()
    run_once(fetch, now=NOW, out_dir=tmp_path)
    run_once(fetch, now=NOW, out_dir=tmp_path)

    journal_path = tmp_path / "journal.jsonl"
    lines = journal_path.read_text().strip().splitlines()
    assert len(lines) == 4  # two runs x two currencies, nothing overwritten


def test_a_currency_whose_fetch_fails_is_recorded_failed_not_partial(tmp_path):
    fetch = FakeFetch(fail_currencies={"BTC"})
    report = run_once(fetch, now=NOW, out_dir=tmp_path)

    assert report["ok"] is False
    by_currency = {r["currency"]: r for r in report["results"]}
    assert by_currency["BTC"]["status"] == "FAILED"
    assert "simulated Deribit outage" in by_currency["BTC"]["reason"]
    assert "slices" not in by_currency["BTC"]  # never a partial/empty surface
    assert by_currency["ETH"]["status"] == "OK"  # one currency's outage doesn't sink the other

    on_disk = json.loads((tmp_path / "BTC" / "2026-09-15.json").read_text())
    assert on_disk["status"] == "FAILED"
    assert "slices" not in on_disk

    journal_records = [json.loads(l) for l in (tmp_path / "journal.jsonl").read_text().strip().splitlines()]
    btc_journal = next(r for r in journal_records if r["currency"] == "BTC")
    assert btc_journal["status"] == "FAILED"
    assert "reason" in btc_journal


def test_both_currencies_failing_is_still_a_completed_honest_run(tmp_path):
    fetch = FakeFetch(fail_currencies={"BTC", "ETH"})
    report = run_once(fetch, now=NOW, out_dir=tmp_path)

    assert report["ok"] is False
    assert all(r["status"] == "FAILED" for r in report["results"])
    # The run itself completes and writes both FAILED records + journal lines
    # rather than raising — a total outage is data (an honest FAILED day),
    # not a crash.
    assert (tmp_path / "BTC" / "2026-09-15.json").exists()
    assert (tmp_path / "ETH" / "2026-09-15.json").exists()
    assert len((tmp_path / "journal.jsonl").read_text().strip().splitlines()) == 2


def test_refitting_the_same_fixture_is_deterministic_to_1e_minus_6(tmp_path):
    fetch_a = FakeFetch()
    fetch_b = FakeFetch()
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"

    report_a = run_once(fetch_a, now=NOW, out_dir=out_a)
    report_b = run_once(fetch_b, now=NOW, out_dir=out_b)

    for currency in ("BTC", "ETH"):
        result_a = next(r for r in report_a["results"] if r["currency"] == currency)
        result_b = next(r for r in report_b["results"] if r["currency"] == currency)
        assert len(result_a["slices"]) == len(result_b["slices"])
        for slice_a, slice_b in zip(result_a["slices"], result_b["slices"]):
            for key in ("a", "b", "rho", "m", "sigma"):
                assert slice_a["params"][key] == pytest.approx(slice_b["params"][key], abs=1e-6)
            assert slice_a["vol_rmse"] == pytest.approx(slice_b["vol_rmse"], abs=1e-6)

    # Byte-identical on disk too, aside from nothing that varies run to run
    # (there is no timestamp-of-write field — `as_of` is the injected `now`).
    btc_a = (out_a / "BTC" / "2026-09-15.json").read_text()
    btc_b = (out_b / "BTC" / "2026-09-15.json").read_text()
    assert btc_a == btc_b


def test_naive_now_is_treated_as_utc(tmp_path):
    fetch = FakeFetch()
    naive_now = datetime(2026, 9, 15, 0, 0, 0)  # no tzinfo

    report = run_once(fetch, now=naive_now, out_dir=tmp_path)

    assert report["date"] == "2026-09-15"
    assert report["ok"] is True
