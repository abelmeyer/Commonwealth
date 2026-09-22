"""A synthetic District 2 panel, written through the loaders' own writers.

Nothing here reaches WRDS and no CRSP row exists anywhere in this module: every
price is a random walk and every symbol is invented. The point is not the
numbers, it is the SHAPE — a universe table and a bars table written to disk
in exactly the format ``districts/d2/universe_loader.py`` and
``districts/d2/bars_loader.py`` produce, through those modules' own
``write_table`` functions, so a test built on this fixture exercises the real
on-disk round trip (CSV, gzip, the two-timestamp columns) rather than a
``MemoryStore`` built by hand.

Used by the trial-#1 rehearsal for T-0007 (D-184): the D2 path through
``intake.register``/``funnel.run`` has never been walked against real files
before this, only against in-memory fakes (``tests/funnel/test_gauntlet_d2.py``).
"""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
import pytest

from cornucopia.loaders import Listing
from districts.d2 import schemas as D2S
from districts.d2.bars_loader import RESEARCH_END
from districts.d2.bars_loader import write_table as write_bars_table
from districts.d2.universe_loader import write_table as write_universe_table

UTC = "UTC"
VENUE = "ALPACA"

#: ~20 symbols, ~400 sessions, one delisted mid-panel — the brief's shape.
N_SYMBOLS = 20
N_SESSIONS = 400
DELISTED_SYMBOL_INDEX = 7
#: The delisted name stops trading a third of the way through the panel, so
#: both "listed the whole time" and "delisted mid-panel" are represented.
DELISTING_SESSION_INDEX = N_SESSIONS // 3


def _symbol(i: int) -> str:
    # Alphabetical-ish, four letters, distinct — never a real ticker.
    return f"ZQ{i:02d}X"


class D2Fixture(NamedTuple):
    universe_path: Path
    bars_path: Path
    symbols: "tuple[str, ...]"
    delisted_symbol: str
    sessions: pd.DatetimeIndex


def _sessions(end: pd.Timestamp, periods: int) -> pd.DatetimeIndex:
    return pd.bdate_range(end=end, periods=periods, tz=UTC)


def _random_walk_bars(symbol: str, sessions: pd.DatetimeIndex, seed: int) -> pd.DataFrame:
    """One synthetic daily panel: random-walk close, OHLC bounding it, volume."""
    rng = np.random.default_rng(seed)
    close = 50.0 * np.exp(np.cumsum(rng.normal(0, 0.02, len(sessions))))
    high = close * (1.0 + rng.uniform(0.0, 0.02, len(sessions)))
    low = close * (1.0 - rng.uniform(0.0, 0.02, len(sessions)))
    open_ = np.clip(close * (1.0 + rng.normal(0, 0.01, len(sessions))), low, high)
    event_ts = sessions + pd.Timedelta(hours=21)  # the closing bell
    return pd.DataFrame(
        {
            D2S.SYMBOL: symbol,
            D2S.VENUE: VENUE,
            D2S.EVENT_TS: event_ts,
            D2S.KNOWN_TS: event_ts + pd.Timedelta(hours=1),  # publication lag
            D2S.OPEN: open_,
            D2S.HIGH: high,
            D2S.LOW: low,
            D2S.CLOSE: close,
            D2S.VOLUME: rng.uniform(10_000, 500_000, len(sessions)),
        }
    )


def build_d2_fixture(
    out_dir: Path,
    *,
    n_symbols: int = N_SYMBOLS,
    n_sessions: int = N_SESSIONS,
    end: pd.Timestamp = RESEARCH_END,
) -> D2Fixture:
    """Write a synthetic universe table + bars panel under ``out_dir/d2/``.

    Both files are written through the real loaders' ``write_table`` — never
    hand-assembled CSV — so a reader (``read_table`` / ``D2BarStore.from_file``)
    sees exactly the on-disk shape a real WRDS pull would leave.
    """
    sessions = _sessions(end, n_sessions)
    symbols = tuple(_symbol(i) for i in range(n_symbols))
    delisted_symbol = symbols[DELISTED_SYMBOL_INDEX]
    delisting_session = sessions[DELISTING_SESSION_INDEX]

    listings = []
    bars_frames = []
    for i, symbol in enumerate(symbols):
        listed_ts = sessions[0] - pd.Timedelta(days=365)
        if symbol == delisted_symbol:
            delisted_ts = delisting_session
            symbol_sessions = sessions[sessions <= delisting_session]
        else:
            delisted_ts = None
            symbol_sessions = sessions
        listings.append(
            Listing(venue=VENUE, symbol=symbol, listed_ts=listed_ts, delisted_ts=delisted_ts)
        )
        bars_frames.append(_random_walk_bars(symbol, symbol_sessions, seed=i))

    universe_path, _ = write_universe_table(listings, out_dir / "d2" / "universe.csv.gz")
    bars_frame = pd.concat(bars_frames, ignore_index=True)
    bars_frame = bars_frame.sort_values(
        [D2S.SYMBOL, D2S.EVENT_TS], kind="stable"
    ).reset_index(drop=True)
    bars_path, _ = write_bars_table(bars_frame, out_dir / "d2" / "bars.csv.gz")

    return D2Fixture(
        universe_path=universe_path,
        bars_path=bars_path,
        symbols=symbols,
        delisted_symbol=delisted_symbol,
        sessions=sessions,
    )


@pytest.fixture
def d2_synthetic_fixture(tmp_path: Path) -> D2Fixture:
    """The pytest entry point: a fresh synthetic D2 panel under ``tmp_path``."""
    return build_d2_fixture(tmp_path)


__all__ = ["D2Fixture", "build_d2_fixture", "d2_synthetic_fixture", "N_SYMBOLS", "N_SESSIONS"]
