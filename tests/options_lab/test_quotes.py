"""options_lab.quotes.build_slice_quotes — Deribit payload -> SliceQuotes.

Fixtures (tests/options_lab/fixtures/deribit/) were generated from KNOWN SVI
parameters (two expiries, BTC and ETH), so the recovered implied vols can be
checked against the planted answer, not just against "some number". Each
expiry also plants exactly one no-bid/no-ask row, one zero-mark_iv row, and
one instrument absent from the book-summary response entirely, so the
drop-accounting fields have a known right answer too.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

from options_lab.quotes import build_slice_quotes
from options_lab.vol_surface import fit_svi_slice

FIXTURES = Path(__file__).parent / "fixtures" / "deribit"
NOW_MS = 1789430400000.0  # 2026-09-15T00:00:00Z, matching the fixtures' generation


def _load(name: str):
    with open(FIXTURES / f"{name}.json") as fh:
        return json.load(fh)


def test_two_expiries_each_clear_the_min_quotes_floor():
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")

    quotes, reports = build_slice_quotes(instruments, book, now_ms=NOW_MS, min_quotes=5)

    assert len(quotes) == 2
    assert [r.skipped_reason for r in reports] == [None, None]
    for slice_quotes in quotes:
        assert slice_quotes.strikes.size == 5  # 7 instruments - 1 no-quote - 1 bad-iv


def test_planted_drops_are_counted_per_slice():
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")

    _, reports = build_slice_quotes(instruments, book, now_ms=NOW_MS, min_quotes=5)

    for report in reports:
        assert report.n_instruments == 8  # 7 quoted + 1 unmatched-in-book-summary
        assert report.n_matched == 7
        assert report.n_dropped_no_quote == 1
        assert report.n_dropped_bad_iv == 1
        assert report.n_usable == 5


def test_forward_is_deribits_underlying_price():
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")

    quotes, reports = build_slice_quotes(instruments, book, now_ms=NOW_MS, min_quotes=5)

    forwards_by_report = [r.forward for r in reports]
    forwards_by_quote = [q.forward for q in quotes]
    assert forwards_by_report == forwards_by_quote
    assert forwards_by_quote == [65000.0, 66500.0]


def test_log_moneyness_matches_strike_over_forward():
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")

    quotes, _ = build_slice_quotes(instruments, book, now_ms=NOW_MS, min_quotes=5)

    first = quotes[0]
    import numpy as np

    assert np.allclose(first.log_moneyness, np.log(first.strikes / first.forward))


def test_recovered_vols_match_the_planted_svi_smile():
    """The fixture's mark_iv values were sampled from a known SVI slice, so a
    fit through the converted SliceQuotes should recover that smile almost
    exactly — this is the round-trip check that the conversion (percent ->
    fraction, strike -> log-moneyness) has no unit or sign error hiding in it.
    """
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")

    quotes, _ = build_slice_quotes(instruments, book, now_ms=NOW_MS, min_quotes=5)

    for slice_quotes in quotes:
        fit = fit_svi_slice(slice_quotes)
        assert fit.vol_rmse < 1e-6


def test_a_slice_with_too_few_usable_quotes_is_reported_not_fabricated():
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")
    quotes, reports = build_slice_quotes(instruments, book, now_ms=NOW_MS, min_quotes=6)

    # Raising the floor above the 5 usable quotes each expiry has must drop
    # both slices — never silently pad one out to clear the new bar.
    assert quotes == []
    for report in reports:
        assert report.skipped_reason is not None
        assert "only 5 usable quotes" in report.skipped_reason


def test_an_expiry_in_the_past_is_reported_not_fitted():
    instruments = _load("btc_instruments")
    book = _load("btc_book_summary")
    far_future_now_ms = NOW_MS + 1000.0 * 365.0 * 24.0 * 3600.0 * 1000.0  # 1000 years later

    quotes, reports = build_slice_quotes(instruments, book, now_ms=far_future_now_ms, min_quotes=5)

    assert quotes == []
    assert all(r.skipped_reason is not None and "not in the future" in r.skipped_reason for r in reports)


def test_instruments_with_no_matching_book_row_are_never_counted_usable():
    instruments = [{
        "instrument_name": "BTC-9-70000-C", "strike": 70000.0,
        "expiration_timestamp": int(NOW_MS + 365 * 24 * 3600 * 1000), "option_type": "call",
    }]
    quotes, reports = build_slice_quotes(instruments, [], now_ms=NOW_MS, min_quotes=1)

    assert quotes == []
    assert reports[0].n_matched == 0
    assert reports[0].n_usable == 0


def test_non_option_and_malformed_rows_are_ignored_not_crashed_on():
    instruments = [
        {"instrument_name": "BTC-PERPETUAL", "strike": None, "expiration_timestamp": None, "option_type": None},
        {"instrument_name": "BTC-9-70000-C"},  # missing strike/expiry entirely
    ]
    quotes, reports = build_slice_quotes(instruments, [], now_ms=NOW_MS, min_quotes=1)

    assert quotes == []
    assert reports == []
