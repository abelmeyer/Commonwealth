"""pandera schema round-trips and the two-timestamp rule (SPEC §5).

The recorder's schemas are the contract every downstream feature is built on,
and ``validate`` is called on the write path — so it has two jobs, and a
property test can hold it to both at once:

* **Accept and preserve.** A conforming frame must come back out unchanged
  except for declared dtype coercion. A validator that quietly reorders, drops,
  rounds or re-types data is corrupting the archive it is supposed to protect,
  and L2 data cannot be bought back (D-011).
* **Reject.** A frame that breaches the contract in ANY way — an extra column, a
  missing column, a value outside a declared bound — must raise, not warn.

The last property in this file is the one that matters most: ``known_ts`` is the
time we could first have known a fact, and every feature in the system computes
on it. It is generated here rather than asserted on one example, because "the
recorder never records a known_ts it did not receive" is a claim about all
inputs.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

import pandas as pd  # noqa: E402
from hypothesis import assume, given  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from pandera.errors import SchemaError, SchemaErrors  # noqa: E402

from cornucopia.recorder import normalize as N  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from cornucopia.recorder.bookdiff import BookDiffer, top_levels  # noqa: E402

pytestmark = pytest.mark.property

SCHEMA_BREACH = (SchemaError, SchemaErrors)

#: Epoch seconds inside pandas' nanosecond range, with room either side.
EPOCHS = st.floats(
    min_value=1_500_000_000.0,
    max_value=1_900_000_000.0,
    allow_nan=False,
    allow_infinity=False,
    allow_subnormal=False,
)

venues = st.sampled_from(["KRAKEN", "BINANCE_FUTURES", "BYBIT"])
symbols = st.sampled_from(["BTC-USD", "ETH-USD-PERP", "SOL-USD"])
prices = st.floats(min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False,
                   allow_subnormal=False)
sizes = st.floats(min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False,
                  allow_subnormal=False)
positive_sizes = st.floats(min_value=0.001, max_value=1e6, allow_nan=False,
                           allow_infinity=False, allow_subnormal=False)
cents = st.integers(min_value=1, max_value=99)


def timestamps():
    return EPOCHS.map(lambda e: pd.Timestamp(e, unit="s", tz="UTC"))


def _common_columns(draw_ts):
    return {
        S.VENUE: venues,
        S.SYMBOL: symbols,
        S.EVENT_TS: draw_ts,
        S.KNOWN_TS: draw_ts,
        S.EVENT_TS_IMPUTED: st.booleans(),
    }


CHANNEL_ROWS = {
    S.CHANNEL_BOOK: st.fixed_dictionaries(
        dict(
            _common_columns(timestamps()),
            **{
                S.SIDE: st.sampled_from(["bid", "ask"]),
                S.PRICE: prices,
                S.SIZE: sizes,
                S.IS_SNAPSHOT: st.booleans(),
            },
        )
    ),
    S.CHANNEL_TRADES: st.fixed_dictionaries(
        dict(
            _common_columns(timestamps()),
            **{
                S.TRADE_ID: st.one_of(st.none(), st.text(alphabet="0123456789", min_size=1, max_size=6)),
                S.SIDE: st.sampled_from(["buy", "sell"]),
                S.PRICE: prices,
                S.SIZE: positive_sizes,
            },
        )
    ),
    S.CHANNEL_FUNDING: st.fixed_dictionaries(
        dict(
            _common_columns(timestamps()),
            **{
                S.FUNDING_RATE: st.floats(min_value=-1.0, max_value=1.0, allow_nan=False,
                                          allow_infinity=False, allow_subnormal=False),
                S.MARK_PRICE: st.one_of(st.none(), prices),
                S.NEXT_FUNDING_TS: st.one_of(st.none(), timestamps()),
            },
        )
    ),
    S.CHANNEL_OPEN_INTEREST: st.fixed_dictionaries(
        dict(_common_columns(timestamps()), **{S.OPEN_INTEREST: sizes})
    ),
    S.CHANNEL_KALSHI_BOOK: st.fixed_dictionaries(
        dict(
            _common_columns(timestamps()),
            **{
                S.SIDE: st.sampled_from(S.KALSHI_SIDE_VALUES),
                S.PRICE: cents,
                S.SIZE: st.integers(min_value=0, max_value=10_000),
                S.IS_SNAPSHOT: st.booleans(),
            },
        )
    ),
    S.CHANNEL_KALSHI_TRADES: st.fixed_dictionaries(
        dict(
            _common_columns(timestamps()),
            **{
                S.TRADE_ID: st.text(alphabet="abc123", min_size=1, max_size=6),
                S.SIDE: st.sampled_from(S.KALSHI_SIDE_VALUES),
                S.PRICE: cents,
                S.SIZE: st.integers(min_value=1, max_value=10_000),
            },
        )
    ),
}

channels = st.sampled_from(sorted(CHANNEL_ROWS))


@st.composite
def conforming_frames(draw, channel=None):
    channel = channel or draw(channels)
    rows = draw(st.lists(CHANNEL_ROWS[channel], min_size=1, max_size=6))
    return channel, pd.DataFrame(rows)


# ---------------------------------------------------------------- round-trip


def _unchanged(before, after) -> bool:
    """Value equality that counts two nulls as the same value.

    A nullable column holding only ``None`` is object-dtyped until coercion
    turns it into ``NaN``/``NaT``. That is the declared dtype being applied, not
    data being lost — the missingness is still missingness. Any other difference
    is a real change and fails.
    """
    if pd.isna(before) and pd.isna(after):
        return True
    return bool(before == after)


@given(payload=conforming_frames())
def test_a_conforming_frame_survives_validation_unchanged(payload):
    channel, df = payload
    validated = S.validate(channel, df)

    assert len(validated) == len(df)
    assert set(validated.columns) == set(df.columns)
    for column in df.columns:
        for row, (before, after) in enumerate(
            zip(df[column].tolist(), validated[column].tolist())
        ):
            assert _unchanged(before, after), (
                f"{channel}.{column} row {row} changed under validation: "
                f"{before!r} -> {after!r}"
            )


@given(payload=conforming_frames())
def test_validation_is_idempotent(payload):
    """Validating twice is validating once. Coercion that is not a fixed point
    would mean the value written to the store depends on how many times the
    write path happened to run."""
    channel, df = payload
    once = S.validate(channel, df)
    twice = S.validate(channel, once)
    pd.testing.assert_frame_equal(once, twice)


@given(payload=conforming_frames())
def test_declared_dtypes_are_enforced_on_the_way_out(payload):
    """``coerce=True`` is what makes the tz-aware UTC contract real; a naive
    timestamp reaching the store is a two-timestamp violation waiting to
    happen."""
    channel, df = payload
    validated = S.validate(channel, df)
    for column in (S.EVENT_TS, S.KNOWN_TS):
        assert str(validated[column].dtype) == "datetime64[ns, UTC]"
    assert validated[S.EVENT_TS_IMPUTED].dtype == bool
    assert validated[S.VENUE].map(lambda v: isinstance(v, str)).all()


# ------------------------------------------------------------- rejection


@given(payload=conforming_frames(), extra=st.text(alphabet="xyz_", min_size=1, max_size=6))
def test_any_extra_column_is_a_contract_breach(payload, extra):
    """``strict=True``: a column the normalizer did not intend is a breach, not
    a bonus. Silent extra columns are how two writers' schemas drift apart."""
    channel, df = payload
    assume(extra not in df.columns)
    df = df.copy()
    df[extra] = 1
    with pytest.raises(SCHEMA_BREACH):
        S.validate(channel, df)


@given(payload=conforming_frames(), which=st.integers(min_value=0, max_value=20))
def test_any_missing_column_is_a_contract_breach(payload, which):
    channel, df = payload
    columns = sorted(df.columns)
    dropped = columns[which % len(columns)]
    with pytest.raises(SCHEMA_BREACH):
        S.validate(channel, df.drop(columns=[dropped]))


@given(
    payload=conforming_frames(channel=S.CHANNEL_TRADES),
    bad_price=st.one_of(st.just(0.0), st.floats(min_value=-1e6, max_value=-0.01,
                                                allow_nan=False, allow_infinity=False)),
)
def test_a_non_positive_trade_price_is_always_rejected(payload, bad_price):
    """A zero or negative print is not a cheap trade, it is a broken feed. Let
    one through and every markout, cost calibration and P&L built on it is
    quietly wrong."""
    _channel, df = payload
    df = df.copy()
    df.loc[df.index[0], S.PRICE] = bad_price
    with pytest.raises(SCHEMA_BREACH):
        S.validate(S.CHANNEL_TRADES, df)


@given(payload=conforming_frames(channel=S.CHANNEL_BOOK), bad_side=st.text(max_size=6))
def test_an_off_enum_book_side_is_always_rejected(payload, bad_side):
    _channel, df = payload
    assume(bad_side not in ("bid", "ask"))
    df = df.copy()
    df.loc[df.index[0], S.SIDE] = bad_side
    with pytest.raises(SCHEMA_BREACH):
        S.validate(S.CHANNEL_BOOK, df)


@given(
    payload=conforming_frames(channel=S.CHANNEL_KALSHI_BOOK),
    # Bounded to what an int64 price column can hold. An unbounded strategy here
    # generates 2**63, which pandas cannot store in the column at all — the
    # assignment blows up before the schema is ever consulted, so the example
    # tests pandas rather than the contract. Out-of-range-for-the-venue is the
    # property; out-of-range-for-the-dtype is a different (and untestable) one.
    bad_price=st.one_of(
        st.integers(min_value=-1_000_000, max_value=0),
        st.integers(min_value=100, max_value=1_000_000),
    ),
)
def test_a_kalshi_price_outside_one_to_ninetynine_cents_is_rejected(payload, bad_price):
    """Kalshi YES contracts live on [1, 99] cents. A 0 or a 100 is a resolved
    market recorded as if it were still trading."""
    _channel, df = payload
    df = df.copy()
    df.loc[df.index[0], S.PRICE] = bad_price
    with pytest.raises(SCHEMA_BREACH):
        S.validate(S.CHANNEL_KALSHI_BOOK, df)


@given(channel=st.text(max_size=12))
def test_an_unknown_channel_is_an_error_not_a_pass(channel):
    """The dangerous default would be "no schema for this channel, so nothing to
    check" — which validates everything."""
    assume(channel not in S.SCHEMAS)
    with pytest.raises(KeyError):
        S.validate(channel, pd.DataFrame())


# ------------------------------------------- the two-timestamp rule, generated


@given(
    event=st.one_of(st.none(), EPOCHS),
    receipt=EPOCHS,
    venue=venues,
    symbol=symbols,
    # positive sizes only: a zero-size level in the venue's book means "absent",
    # and the recorder collapses the two on purpose (a reader cannot tell them
    # apart, so the recorder must not pretend it can).
    bids=st.dictionaries(prices, positive_sizes, min_size=1, max_size=3),
    asks=st.dictionaries(prices, positive_sizes, min_size=1, max_size=3),
)
def test_normalized_book_snapshots_always_satisfy_the_schema_and_the_clock(
    event, receipt, venue, symbol, bids, asks
):
    """Normalize → validate, for any book: the two-timestamp rule holds on every
    emitted row and the result is storable.

    ``known_ts`` is always the receipt time — the moment *we* could know it —
    and ``event_ts_imputed`` is True exactly when the venue gave us no
    timestamp of its own. An imputation that were ever silent would let a
    feature compute on a venue clock while believing it was on ours.
    """
    book = SimpleNamespace(
        exchange=venue,
        symbol=symbol,
        timestamp=event,
        delta=None,
        book=SimpleNamespace(bids=bids, asks=asks),
    )
    rows = BookDiffer(record_depth=None, snapshot_seconds=None).normalize(book, receipt)
    assert len(rows) == len(bids) + len(asks)

    expected_known = pd.Timestamp(receipt, unit="s", tz="UTC")
    for row in rows:
        assert row[S.KNOWN_TS] == expected_known
        assert row[S.EVENT_TS_IMPUTED] is (event is None)
        if event is None:
            assert row[S.EVENT_TS] == expected_known
        else:
            assert row[S.EVENT_TS] == pd.Timestamp(event, unit="s", tz="UTC")
        assert row[S.IS_SNAPSHOT] is True

    S.validate(S.CHANNEL_BOOK, pd.DataFrame(rows))


@given(
    event=st.one_of(st.none(), EPOCHS),
    receipt=EPOCHS,
    venue=venues,
    symbol=symbols,
    side=st.sampled_from(["BUY", "SELL", "buy", "sell"]),
    price=prices,
    amount=positive_sizes,
    trade_id=st.one_of(st.none(), st.integers(min_value=0, max_value=10**9)),
)
def test_normalized_trades_always_satisfy_the_schema_and_the_clock(
    event, receipt, venue, symbol, side, price, amount, trade_id
):
    trade = SimpleNamespace(
        exchange=venue, symbol=symbol, side=side, amount=amount, price=price,
        id=trade_id, timestamp=event,
    )
    rows = N.normalize_trade(trade, receipt)
    assert len(rows) == 1
    row = rows[0]

    assert row[S.KNOWN_TS] == pd.Timestamp(receipt, unit="s", tz="UTC")
    assert row[S.EVENT_TS_IMPUTED] is (event is None)
    assert row[S.SIDE] == side.lower()
    assert row[S.TRADE_ID] == (None if trade_id is None else str(trade_id))

    S.validate(S.CHANNEL_TRADES, pd.DataFrame(rows))


@given(
    event=st.one_of(st.none(), EPOCHS),
    receipt=EPOCHS,
    venue=venues,
    symbol=symbols,
    rate=st.floats(min_value=-1.0, max_value=1.0, allow_nan=False, allow_infinity=False,
                   allow_subnormal=False),
    mark=st.one_of(st.none(), prices),
    next_funding=st.one_of(st.none(), EPOCHS),
    open_interest=sizes,
)
def test_normalized_funding_and_open_interest_satisfy_their_schemas(
    event, receipt, venue, symbol, rate, mark, next_funding, open_interest
):
    funding = SimpleNamespace(
        exchange=venue, symbol=symbol, rate=rate, mark_price=mark,
        next_funding_time=next_funding, timestamp=event,
    )
    rows = N.normalize_funding(funding, receipt)
    assert rows[0][S.KNOWN_TS] == pd.Timestamp(receipt, unit="s", tz="UTC")
    assert rows[0][S.EVENT_TS_IMPUTED] is (event is None)
    S.validate(S.CHANNEL_FUNDING, pd.DataFrame(rows))

    oi = SimpleNamespace(
        exchange=venue, symbol=symbol, open_interest=open_interest, timestamp=event
    )
    oi_rows = N.normalize_open_interest(oi, receipt)
    assert oi_rows[0][S.KNOWN_TS] == pd.Timestamp(receipt, unit="s", tz="UTC")
    S.validate(S.CHANNEL_OPEN_INTEREST, pd.DataFrame(oi_rows))


@given(
    event=st.one_of(st.none(), EPOCHS),
    receipt=EPOCHS,
    venue=venues,
    symbol=symbols,
    depth=st.one_of(st.none(), st.integers(min_value=1, max_value=4)),
    books=st.lists(
        st.tuples(
            st.dictionaries(prices, positive_sizes, min_size=0, max_size=6),
            st.dictionaries(prices, positive_sizes, min_size=0, max_size=6),
        ),
        min_size=1,
        max_size=8,
    ),
)
def test_recorded_book_stream_reconstructs_the_top_n_for_any_sequence_of_books(
    event, receipt, venue, symbol, depth, books
):
    """The property D-114 broke: a recorded book stream must be *reconstructable*.

    For ANY sequence of book states the venue hands us, folding the emitted rows
    with the reader's own last-write-wins semantics must reproduce the recorded
    top-N exactly — which requires an explicit size-0 row for every level that
    leaves, including levels pushed out of the depth window rather than cancelled
    by the venue. The shipped recorder wrote the venue's delta verbatim and had
    no way to emit those, so a reader accumulated every price ever quoted.
    """
    differ = BookDiffer(record_depth=depth, snapshot_seconds=None)
    state = {"bid": {}, "ask": {}}

    for i, (bids, asks) in enumerate(books):
        book = SimpleNamespace(
            exchange=venue,
            symbol=symbol,
            timestamp=event,
            delta={"bid": [], "ask": []},  # contents deliberately never read
            book=SimpleNamespace(bids=bids, asks=asks),
        )
        rows = differ.normalize(book, receipt + i)
        if rows:
            S.validate(S.CHANNEL_BOOK, pd.DataFrame(rows))
        for row in rows:
            if row[S.IS_SNAPSHOT] and row is rows[0]:
                state = {"bid": {}, "ask": {}}
            if row[S.SIZE] > 0:
                state[row[S.SIDE]][row[S.PRICE]] = row[S.SIZE]
            else:
                state[row[S.SIDE]].pop(row[S.PRICE], None)

        assert state == {
            "bid": top_levels(bids, "bid", depth),
            "ask": top_levels(asks, "ask", depth),
        }
        if depth is not None:
            assert len(state["bid"]) <= depth and len(state["ask"]) <= depth
