"""D2District: the SPEC §4 District protocol, assembled end-to-end."""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.loaders import Listing
from districts.d2.calendar import NYSECalendar
from districts.d2.costs import D2CostModel
from districts.d2.district import D2District
from districts.d2.execute import PaperExecutionAdapter
from districts.d2.universe import D2Universe

UTC = "UTC"

LISTINGS = [
    Listing("ALPACA", "AAPL", pd.Timestamp("2020-01-01", tz=UTC)),
    Listing("ALPACA", "LEH", pd.Timestamp("2007-01-01", tz=UTC),
            delisted_ts=pd.Timestamp("2008-09-17", tz=UTC)),
]


def _district() -> D2District:
    uni = D2Universe.from_listings("ALPACA", LISTINGS)
    return D2District(universe=uni)


def test_implements_every_protocol_method():
    d = _district()
    for method in ("universe", "bars", "book", "costs", "execute", "calendar"):
        assert callable(getattr(d, method)), f"D2District.{method} missing/not callable"


def test_universe_delegates_to_d2universe_pit_semantics():
    d = _district()
    asof = pd.Timestamp("2008-01-01", tz=UTC)  # LEH alive, dead today
    symbols = {i.symbol for i in d.universe(asof)}
    assert "LEH" in symbols
    today = pd.Timestamp("2026-08-01", tz=UTC)
    assert "LEH" not in {i.symbol for i in d.universe(today)}


def test_book_is_always_none_no_l2_for_d2():
    d = _district()
    (aapl,) = [i for i in d.universe(pd.Timestamp("2024-01-01", tz=UTC)) if i.symbol == "AAPL"]
    assert d.book(aapl, pd.Timestamp("2024-01-01", tz=UTC)) is None


def test_costs_returns_a_spec_6_callable():
    d = _district()
    model = d.costs()
    bps_expected, bps_std = model("AAPL", size=1_000.0, urgency=0.5, tod=0.5)
    assert isinstance(bps_expected, float) and isinstance(bps_std, float)


def test_execute_returns_the_no_op_stub():
    d = _district()
    adapter = d.execute()
    assert isinstance(adapter, PaperExecutionAdapter)
    assert adapter.mode == "paper_stub"


def test_calendar_returns_nyse_calendar():
    d = _district()
    assert isinstance(d.calendar(), NYSECalendar)


def test_bars_pit_guard_never_returns_known_ts_after_asof():
    d = _district()
    asof = pd.Timestamp("2024-01-15T12:00:00Z")  # mid-session, before that day's close+lag
    bars = d.bars(asof, lookback=10)
    assert (bars["known_ts"] <= asof).all()


def test_bars_int_lookback_returns_at_most_that_many_sessions_per_symbol():
    d = _district()
    asof = pd.Timestamp("2024-02-01T22:00:00Z")
    bars = d.bars(asof, lookback=5)
    counts = bars.groupby("symbol").size()
    assert (counts <= 5).all()
    assert (counts > 0).any()


def test_bars_timedelta_lookback():
    d = _district()
    asof = pd.Timestamp("2024-02-01T22:00:00Z")
    lookback = pd.Timedelta(days=10)
    bars = d.bars(asof, lookback=lookback)
    assert not bars.empty
    assert (bars["event_ts"] <= asof).all()
    # session-close timestamps land a few hours off a raw calendar subtraction
    # (a session's event_ts is 20:00-21:00 UTC, not midnight); one day of
    # slack absorbs that without loosening the actual invariant (no bar older
    # than roughly `lookback`).
    assert (bars["event_ts"] >= asof - lookback - pd.Timedelta(days=1)).all()


def test_bars_excludes_delisted_names_after_delisting():
    d = _district()
    asof = pd.Timestamp("2024-01-01T22:00:00Z")  # long after LEH delisted
    bars = d.bars(asof, lookback=30)
    assert "LEH" not in set(bars["symbol"])


def test_bars_naive_asof_rejected():
    d = _district()
    with pytest.raises(ValueError):
        d.bars(pd.Timestamp("2024-01-01"), lookback=5)


def test_bars_rejects_non_positive_int_lookback():
    d = _district()
    with pytest.raises(ValueError):
        d.bars(pd.Timestamp("2024-01-01", tz=UTC), lookback=0)


def test_bars_rejects_bool_lookback():
    d = _district()
    with pytest.raises(TypeError):
        d.bars(pd.Timestamp("2024-01-01", tz=UTC), lookback=True)


def test_default_construction_uses_committed_config():
    """No args: D2District() must build from config/d2_universe.yaml, not
    require a caller to hand-wire every collaborator."""
    d = D2District()
    # Before WCOM/ENE's respective 2002 delistings — see test_universe.py's
    # survivorship-safety test for why the asof must precede the delisting.
    asof = pd.Timestamp("2001-06-01", tz=UTC)
    symbols = {i.symbol for i in d.universe(asof)}
    assert {"WCOM", "ENE"} <= symbols  # from config/d2_universe.yaml
