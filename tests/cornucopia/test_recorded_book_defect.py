"""The D-114 diagnosis, pinned against the real recorded data that produced it.

These are not tests of code we wrote. They are tests of a *claim about the
committed store*, kept executable so the diagnosis stays checkable after the fix
lands and nobody has to take the write-up's word for it. Every number in
``cornucopia/recorder/bookdiff.py``'s module docstring is asserted here.

The claim, in one sentence: the shipped ``book_l2`` stream records adds for
prices outside the depth window and almost never records their removals, so no
price-keyed reader can be correct — the defect is in the recording, not the
reading.

``pyarrow`` is not in ``requirements-dev.txt`` (D-031 keeps CI installs fast), so
these skip in CI and must be run by hand:

    pip install pyarrow && python -m pytest tests/cornucopia/test_recorded_book_defect.py -q
"""
from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "real"
DEPTH = 3  # RECORDER_BOOK_MAX_DEPTH on the VPS since 2026-08-06 (ops/operator-log.md)

pytest.importorskip("pyarrow", reason="D-031: parquet reader is not a CI dependency")
if not (FIXTURES / "book_l2__KRAKEN.BTC-USD.parquet").exists():  # pragma: no cover
    pytest.skip("fixtures/real/ not present", allow_module_level=True)

SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]


@pytest.fixture(scope="module")
def books():
    import pandas as pd

    return {s: pd.read_parquet(FIXTURES / f"book_l2__KRAKEN.{s}.parquet") for s in SYMBOLS}


def replay_truncating(df, depth=DEPTH):
    """cryptofeed's own book, exactly: apply the update, then truncate to depth.

    Returns ``(beyond_window_adds, in_window_adds, removals, removals_of_beyond,
    leaked_prices)`` where *leaked* prices got an add beyond the window and never
    a removal — the levels a price-keyed reader keeps forever.
    """
    book = {"bid": {}, "ask": {}}
    current_snapshot = None
    beyond = inside = removals = removals_of_beyond = 0
    pending_beyond: set = set()

    for row in df.itertuples(index=False):
        side, price, size = row.side, row.price, row.size
        if row.is_snapshot:
            if current_snapshot != row.known_ts:
                book = {"bid": {}, "ask": {}}
                current_snapshot = row.known_ts
            book[side][price] = size
            continue
        if size > 0:
            book[side][price] = size
            ordered = sorted(book[side], reverse=(side == "bid"))
            if ordered.index(price) + 1 > depth:
                beyond += 1
                pending_beyond.add((side, price))
            else:
                inside += 1
                pending_beyond.discard((side, price))
            for stale in ordered[depth:]:
                del book[side][stale]
        else:
            removals += 1
            if (side, price) in pending_beyond:
                removals_of_beyond += 1
            pending_beyond.discard((side, price))
            book[side].pop(price, None)
    return beyond, inside, removals, removals_of_beyond, pending_beyond


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_every_recorded_snapshot_carries_exactly_three_levels_a_side(symbol, books):
    """Not the exporter's doing and not cryptofeed's delta semantics: the
    recorder ran with ``book_max_depth=3`` and cryptofeed's OrderBook physically
    deleted everything past rank 3 before the snapshot was ever read."""
    snaps = books[symbol][books[symbol].is_snapshot]
    assert len(snaps) > 0
    per_side = snaps.groupby([snaps.known_ts, snaps.side]).size()
    assert set(per_side.unique()) == {DEPTH}


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_a_third_or_more_of_recorded_adds_are_outside_the_recorded_window(symbol, books):
    """cryptofeed appends every venue update to ``delta`` and only then truncates,
    so the stream is full of adds for prices its own book had already discarded.
    Measured 2026-08-10: BTC 44.7%, ETH 33.1%, SOL 49.3%."""
    beyond, inside, _, _, _ = replay_truncating(books[symbol])
    assert beyond / (beyond + inside) > 0.30


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_removals_are_recorded_for_in_window_prices_and_essentially_never_for_others(
    symbol, books
):
    """The mechanism, isolated: cryptofeed drops the venue's size-0 message when
    the price is not in its (truncated) book. Measured 2026-08-10: of 7,744
    recorded BTC removals, 2 match a beyond-window add; ETH and SOL, 0."""
    beyond, _, removals, removals_of_beyond, _ = replay_truncating(books[symbol])
    assert removals > 0, "removals ARE recorded — the stream is not removal-free"
    assert removals_of_beyond <= 2
    assert removals_of_beyond / beyond < 0.001


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_prices_leak_permanently_into_any_price_keyed_reconstruction(symbol, books):
    beyond_prices = replay_truncating(books[symbol])[4]
    assert len(beyond_prices) > 50


def test_the_reader_rots_to_a_crossed_book_within_half_an_hour_on_btc(books):
    """The headline of tests/fillsim_validation/REPORT.md, reproduced from the
    recorder's side: 3 levels a side at the snapshot; 1,596 bids / 1,448 asks and
    a −40 bps spread 25 minutes later. ``costs/book.py`` is not at fault — it is
    a correct fold of an incomplete stream."""
    import pandas as pd

    from costs.book import book_state

    df = books["BTC-USD"]
    first_snapshot = df.loc[df.is_snapshot, "known_ts"].min()
    at_snapshot = book_state(df, first_snapshot, validate=False)
    assert len(at_snapshot.bids) == DEPTH and len(at_snapshot.asks) == DEPTH
    assert at_snapshot.spread_bps > 0

    later = book_state(df, first_snapshot + pd.Timedelta(minutes=25), validate=False)
    assert len(later.bids) > 1_000 and len(later.asks) > 1_000
    assert later.spread_bps < -20
