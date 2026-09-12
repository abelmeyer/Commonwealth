"""The real D2 universe: CRSP membership written to disk, read back, traded on.

Nothing here reaches WRDS — the loader's own injection seam takes the same
fake connection ``test_wrds_source.py`` uses, so the path under test is the
shipped one from SQL rows through the parquet table to
``D2District.universe(asof)``.
"""
from __future__ import annotations

import pandas as pd
import pytest

from districts.d2 import D2District, D2Universe
from districts.d2 import universe_loader as UL
from districts.d2.universe_loader import LicenceViolation

from .test_wrds_source import FakeConnection, _conn

UTC = "UTC"


@pytest.fixture
def table(tmp_path):
    """The loader's own path, end to end, into a temporary file."""
    listings = UL.load_from_wrds(source=_source())
    path, frame = UL.write_table(listings, tmp_path / "d2" / "universe.csv.gz")
    return path, frame


def _source():
    from districts.d2.wrds_source import WRDSEquityDataSource

    return WRDSEquityDataSource(_conn())


def test_the_written_table_round_trips_through_listings(table):
    path, frame = table
    assert path.is_file()
    assert set(frame["symbol"]) == {"AAPL", "LEH"}
    back = UL.frame_to_listings(UL.read_table(path))
    assert {l.symbol for l in back} == {"AAPL", "LEH"}
    leh = [l for l in back if l.symbol == "LEH"][0]
    assert leh.delisted_ts == pd.Timestamp("2008-09-18", tz=UTC)
    assert [l for l in back if l.symbol == "AAPL"][0].delisted_ts is None


def test_a_delisted_name_is_in_the_universe_while_it_traded_and_not_after(table):
    """The survivorship question, asked of the real table: Lehman is in the
    2008 universe and out of the 2010 one, and being gone today does not
    erase it from the past."""
    path, _ = table
    universe = D2Universe.from_store(path)
    during = {i.symbol for i in universe.universe(pd.Timestamp("2008-06-30", tz=UTC))}
    assert during == {"AAPL", "LEH"}
    after = {i.symbol for i in universe.universe(pd.Timestamp("2010-01-04", tz=UTC))}
    assert after == {"AAPL"}, "a delisted name leaves the universe at its delisting, not retroactively"
    before_it_listed = {i.symbol for i in universe.universe(pd.Timestamp("1990-01-02", tz=UTC))}
    assert before_it_listed == {"AAPL"}


def test_the_district_pairs_the_real_table_with_the_wrds_source(table):
    path, _ = table
    conn = _conn()
    district = D2District.from_wrds(universe_path=path, connection=conn)
    names = {i.symbol for i in district.universe(pd.Timestamp("2008-06-30", tz=UTC))}
    assert names == {"AAPL", "LEH"}
    bars = district.bars(pd.Timestamp("2023-01-31", tz=UTC), pd.Timedelta(days=60))
    assert not bars.empty and set(bars["symbol"]) == {"AAPL"}
    assert any("crsp.dsf" in sql for sql, _ in conn.calls), "prices come from CRSP, not the fixture"


def test_the_district_refuses_the_d2_holdout_through_the_real_source(table):
    from districts.d2.wrds_source import HoldoutReachError

    path, _ = table
    district = D2District.from_wrds(universe_path=path, connection=_conn())
    with pytest.raises(HoldoutReachError):
        district.bars(pd.Timestamp("2024-08-01", tz=UTC), pd.Timedelta(days=30))


def test_a_missing_table_names_the_loader_instead_of_falling_back(tmp_path):
    with pytest.raises(FileNotFoundError, match="universe_loader"):
        D2Universe.from_store(tmp_path / "absent.csv.gz")


def test_the_writer_refuses_any_in_repo_path_outside_data():
    """The academic licence made structural: a CRSP row cannot be written
    somewhere committable, whatever the caller passes (D-142)."""
    with pytest.raises(LicenceViolation, match="data/"):
        UL.write_table([], UL.REPO_ROOT / "config" / "universe.csv.gz")
    with pytest.raises(LicenceViolation):
        UL.write_table([], UL.REPO_ROOT / "districts" / "d2" / "universe.csv.gz")


def test_the_summary_reports_counts_and_spans_and_never_a_row(table):
    _, frame = table
    text = UL.summarize(frame)
    assert "2 listing intervals" in text
    assert "1 ended, 1 still open at the end of the data" in text
    assert "AAPL" not in text and "LEH" not in text


def test_the_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    target = tmp_path / "universe.csv.gz"
    real = UL.load_from_wrds
    monkeypatch.setattr(UL, "load_from_wrds", lambda **kw: real(source=_source()))
    assert UL.main(["--dry-run", "--out", str(target)]) == 0
    assert not target.exists()
    assert "DRY RUN" in capsys.readouterr().out


def test_an_empty_crsp_answer_writes_an_empty_table_rather_than_guessing(tmp_path):
    from districts.d2.wrds_source import WRDSEquityDataSource

    source = WRDSEquityDataSource(FakeConnection({}))
    path, frame = UL.write_table(UL.load_from_wrds(source=source), tmp_path / "u.csv.gz")
    assert frame.empty and path.is_file()
    assert UL.summarize(frame) == "0 listings"


def test_the_username_is_read_from_the_env_file_not_only_the_environment(tmp_path, monkeypatch):
    """The first real run failed here: the operator's `.env` carried
    WRDS_USERNAME and the loader, reading only os.environ, told them to set
    the thing they had already set."""
    monkeypatch.delenv("WRDS_USERNAME", raising=False)
    (tmp_path / ".env").write_text("SOMETHING=else\nWRDS_USERNAME=abel_duke\n", encoding="utf-8")
    assert UL.username_from_env_file(tmp_path) == "abel_duke"

    empty = tmp_path / "empty"
    empty.mkdir()
    assert UL.username_from_env_file(empty) is None
    monkeypatch.setenv("WRDS_USERNAME", "from_environment")
    assert UL.username_from_env_file(empty) == "from_environment"


def test_a_quoted_username_loses_its_quotes(tmp_path, monkeypatch):
    monkeypatch.delenv("WRDS_USERNAME", raising=False)
    (tmp_path / ".env").write_text('WRDS_USERNAME="quoted_user"\n', encoding="utf-8")
    assert UL.username_from_env_file(tmp_path) == "quoted_user"
