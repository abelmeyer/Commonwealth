"""District 2's price panel: CRSP rows → disk → the PIT loader → a strategy.

Nothing here reaches WRDS. The loader's injection seam takes the same fake
connection ``test_wrds_source.py`` uses, so the path under test is the shipped
one, from SQL rows through the gzipped table to ``PITLoader.load``.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.loaders.pit import PITLoader
from cornucopia.loaders.store import MemoryStore
from districts.d2 import bars_loader as BL
from districts.d2.schemas import CHANNEL_D2_BARS, SCHEMAS as D2_SCHEMAS
from districts.d2.universe_loader import LicenceViolation

from .test_wrds_source import _conn

UTC = "UTC"


def _source():
    from districts.d2.wrds_source import WRDSEquityDataSource

    return WRDSEquityDataSource(_conn())


@pytest.fixture
def panel(tmp_path):
    """The loader's own path, end to end, into a temporary file."""
    frame = BL.load_from_wrds(
        ["AAPL"],
        pd.Timestamp("2023-01-01", tz=UTC),
        pd.Timestamp("2023-01-31", tz=UTC),
        connection=_conn(),
    )
    path, frame = BL.write_table(frame, tmp_path / "d2" / "bars.csv.gz")
    return path, frame


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------


def test_the_panel_round_trips_through_disk(panel):
    path, frame = panel
    assert path.is_file()
    assert len(frame) == 3
    back = BL.read_table(path)
    assert list(back.columns) == list(BL.COLUMNS)
    assert len(back) == 3
    # The schema survived the CSV round trip, tz included.
    assert str(back[BL.S.KNOWN_TS].dtype) == "datetime64[ns, UTC]"
    assert (back[BL.S.KNOWN_TS] >= back[BL.S.EVENT_TS]).all()


def test_a_missing_panel_names_the_loader_rather_than_returning_empty(tmp_path):
    with pytest.raises(FileNotFoundError, match="bars_loader"):
        BL.read_table(tmp_path / "nope.csv.gz")


def test_writing_crsp_rows_inside_the_repo_outside_data_is_refused():
    """The licence rule is structural, not documentary (D-142)."""
    with pytest.raises(LicenceViolation, match="academic licence"):
        BL.write_table(pd.DataFrame(columns=list(BL.COLUMNS)), BL.REPO_ROOT / "districts" / "x.csv.gz")


def test_summarize_reports_counts_and_spans_but_never_a_price(panel):
    _, frame = panel
    line = BL.summarize(frame)
    assert "3 bars" in line and "1 symbols" in line
    for price in ("125", "126", "130", "131"):
        assert price not in line, "a CRSP price must never reach a printed summary"


# ---------------------------------------------------------------------------
# Choosing the names
# ---------------------------------------------------------------------------


def _universe():
    return pd.DataFrame(
        [
            {"venue": "ALPACA", "symbol": "ZZZZ", "listed_ts": "1990-01-01T00:00:00Z", "delisted_ts": None},
            {"venue": "ALPACA", "symbol": "AAPL", "listed_ts": "1980-12-12T00:00:00Z", "delisted_ts": None},
            {"venue": "ALPACA", "symbol": "LEH", "listed_ts": "1994-05-31T00:00:00Z", "delisted_ts": "2008-09-18T00:00:00Z"},
        ]
    )


def test_selection_takes_names_open_at_the_asof_date():
    during = BL.select_symbols(_universe(), pd.Timestamp("2008-06-30", tz=UTC))
    assert during == ["AAPL", "LEH", "ZZZZ"]
    after = BL.select_symbols(_universe(), pd.Timestamp("2010-01-04", tz=UTC))
    assert after == ["AAPL", "ZZZZ"], "a name that had already stopped trading has no bars to pull"


def test_the_cap_is_alphabetical_and_therefore_not_a_liquidity_screen():
    """If the cap sorted by anything price- or volume-derived it would be a
    selection nobody registered. Alphabetical is arbitrary on purpose."""
    assert BL.select_symbols(_universe(), pd.Timestamp("2008-06-30", tz=UTC), 2) == ["AAPL", "LEH"]
    assert BL.select_symbols(_universe(), pd.Timestamp("2008-06-30", tz=UTC), None) == [
        "AAPL",
        "LEH",
        "ZZZZ",
    ]


def test_selection_requires_a_tz_aware_asof():
    with pytest.raises(ValueError, match="tz-aware"):
        BL.select_symbols(_universe(), pd.Timestamp("2008-06-30"))


def test_chunking_preserves_order_and_covers_every_symbol():
    chunks = BL.chunked(["A", "B", "C", "D", "E"], 2)
    assert chunks == [("A", "B"), ("C", "D"), ("E",)]
    assert [s for c in chunks for s in c] == ["A", "B", "C", "D", "E"]


def test_the_pull_queries_in_chunks_and_concatenates(monkeypatch):
    conn = _conn()
    frame = BL.load_from_wrds(
        ["AAPL", "AAPL", "AAPL"],
        pd.Timestamp("2023-01-01", tz=UTC),
        pd.Timestamp("2023-01-31", tz=UTC),
        connection=conn,
        chunk_size=2,
    )
    bar_queries = [c for c in conn.calls if "crsp.dsf" in c[0]]
    assert len(bar_queries) == 2, "three symbols at chunk size two is two round trips"
    assert len(frame) == 6


# ---------------------------------------------------------------------------
# The holdout
# ---------------------------------------------------------------------------


def test_the_default_end_stops_before_the_locked_holdout():
    from districts.d2.wrds_source import D2_HOLDOUT_START

    assert BL.RESEARCH_END < D2_HOLDOUT_START


def test_the_cli_refuses_an_end_inside_the_holdout(capsys, tmp_path):
    code = BL.main(
        ["--end", "2025-01-01", "--universe", str(tmp_path / "u.csv.gz"), "--dry-run"]
    )
    assert code == 2
    assert "holdout" in capsys.readouterr().err


def test_a_pull_reaching_the_holdout_is_refused_before_any_sql():
    """The source's own guard, reached through this loader: no SQL is sent."""
    from holdout import HoldoutReachError

    conn = _conn()
    with pytest.raises(HoldoutReachError):
        BL.load_from_wrds(
            ["AAPL"],
            pd.Timestamp("2024-06-01", tz=UTC),
            pd.Timestamp("2024-08-01", tz=UTC),
            connection=conn,
        )
    assert conn.calls == [], "a refusal must not depend on what the query would have returned"


# ---------------------------------------------------------------------------
# Serving it to the funnel
# ---------------------------------------------------------------------------


def test_the_store_serves_the_panel_through_the_pit_loader(panel):
    path, _ = panel
    store = BL.D2BarStore.from_file(path)
    assert store.list_feeds(CHANNEL_D2_BARS) == [("ALPACA", "AAPL")]
    assert store.list_feeds("trades") == [], "the store holds one channel and says so"

    loader = PITLoader(store, schemas=D2_SCHEMAS)
    rows = loader.load(
        CHANNEL_D2_BARS,
        "ALPACA",
        "AAPL",
        pd.Timestamp("2023-01-01", tz=UTC),
        pd.Timestamp("2023-01-31", tz=UTC),
    )
    assert len(rows) == 3
    assert rows[BL.S.KNOWN_TS].is_monotonic_increasing


def test_the_loader_windows_on_known_ts_not_event_ts(panel):
    """The publication lag is the whole point: a bar is not loadable until it
    was published, even though it is *about* the session that already closed."""
    path, frame = panel
    store = BL.D2BarStore.from_file(path)
    loader = PITLoader(store, schemas=D2_SCHEMAS)
    first = frame.sort_values(BL.S.EVENT_TS).iloc[0]
    # A window ending one second before the first bar's known_ts sees nothing,
    # although that session's event_ts is inside it.
    rows = loader.load(
        CHANNEL_D2_BARS,
        "ALPACA",
        "AAPL",
        pd.Timestamp("2023-01-01", tz=UTC),
        first[BL.S.KNOWN_TS] - pd.Timedelta(seconds=1),
    )
    assert rows.empty
    assert first[BL.S.EVENT_TS] < first[BL.S.KNOWN_TS]


def test_the_d2_registry_refuses_a_recorder_channel_and_vice_versa(panel):
    """The two registries are separate on purpose: a D2 loader must not claim
    to serve `trades`, and the recorder's must not claim to serve daily bars —
    the nightly QC audit walks the recorder's registry looking for feeds that
    have gone quiet, and an equities panel is not a feed that can go quiet."""
    path, _ = panel
    d2 = PITLoader(BL.D2BarStore.from_file(path), schemas=D2_SCHEMAS)
    with pytest.raises(KeyError, match="d2_daily_bars"):
        d2.load("trades", "KRAKEN", "BTC-USD", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))

    recorder = PITLoader(MemoryStore())
    with pytest.raises(KeyError, match="unknown channel 'd2_daily_bars'"):
        recorder.load(CHANNEL_D2_BARS, "ALPACA", "AAPL", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))


def test_a_memory_store_can_hold_d2_bars_when_handed_the_d2_registry(panel):
    """The same generalization, from the other side: the in-memory store is
    the one the lookahead tests use, and it must be able to hold a D2 panel."""
    _, frame = panel
    store = MemoryStore(D2_SCHEMAS)
    assert store.ingest(CHANNEL_D2_BARS, frame) == 3
    assert store.list_feeds(CHANNEL_D2_BARS) == [("ALPACA", "AAPL")]
