"""Rigging for the ``python -m funnel.run`` tests.

Everything here is deterministic and offline: synthetic frames from
``tools.synth_market_data`` in a ``MemoryStore``, the canonical MLflow fake,
and a scripted step-1 client. No test in this package touches a live API, a
live database, an MLflow server, ArcticDB, or recorded market data.

The manifest is the REAL ``tributes/microstructure/T-0002-order-flow-imbalance.md``,
copied to a temp directory and given a crystallized holdout snapshot through
``intake.registrar.snapshot_into_manifest_text`` — the same function
registration uses. Using the real document is the point: if the manifest's
registered parameters or its declared universe change, these tests change
colour, which is the drift alarm ``funnel.bindings`` promises.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Sequence, Tuple

import numpy as np
import pandas as pd

from cornucopia.loaders.store import MemoryStore
from cornucopia.recorder import schemas as S
from cornucopia.trials import TrialRegistry, TrialsConfig
from holdout import crystallize
from intake.registrar import snapshot_into_manifest_text
from tests.cornucopia.test_trials import FakeMlflowClient
from tools.synth_market_data import generate_book, generate_trades

REPO_ROOT = Path(__file__).resolve().parents[2]
T0002_MANIFEST = REPO_ROOT / "tributes" / "microstructure" / "T-0002-order-flow-imbalance.md"

VENUE = "KRAKEN"
SYMBOLS: Tuple[str, ...] = ("BTC-USD", "ETH-USD", "SOL-USD")
PRICES = {"BTC-USD": 60_000.0, "ETH-USD": 3_000.0, "SOL-USD": 150.0}

DATA_START = pd.Timestamp("2026-08-05T00:00:00Z")
TRADE_FREQ = "30s"
BOOK_FREQ = "120s"
#: Six hours of tape, of which the fixture's holdout boundary leaves three
#: readable. Long relative to the manifest's 5-minute label horizon on purpose:
#: a label that covers a large share of the sample disables purged CV
#: (``funnel.data.MAX_LABEL_SHARE``), and a fixture sitting near that edge
#: would make every purge assertion a coin flip.
TRADE_PERIODS = 720
BOOK_PERIODS = 180

#: Length of each one-sided run of taker flow. Longer than the widest swept
#: window (30) so every cell of the ±50% surface actually signals — a sweep in
#: which no configuration ever trades produces an undefined Sharpe everywhere
#: and tests nothing about the funnel.
FLOW_RUN = 40


def streaky_trades(
    *,
    symbol: str,
    periods: int = TRADE_PERIODS,
    start: pd.Timestamp = DATA_START,
    freq: str = TRADE_FREQ,
    seed: int = 5,
) -> pd.DataFrame:
    """Synthetic prints whose taker side comes in one-sided runs.

    ``generate_trades`` draws sides independently, so order-flow imbalance
    hovers around zero and the strategy under test never fires. Real
    aggressive flow is autocorrelated; blocks of one-sided prints are the
    crude version of that, and they are what make this fixture exercise the
    gauntlet rather than the empty-sweep error path.
    """
    df = generate_trades(
        periods=periods,
        start=start,
        freq=freq,
        venue=VENUE,
        symbol=symbol,
        mid_price=PRICES[symbol],
        seed=seed,
    )
    sides = np.where((np.arange(len(df)) // FLOW_RUN) % 2 == 0, "buy", "sell")
    df = df.copy()
    df[S.SIDE] = sides
    return S.validate(S.CHANNEL_TRADES, df)


def synth_store(
    *,
    symbols: Sequence[str] = SYMBOLS,
    periods: int = TRADE_PERIODS,
    book_periods: int = BOOK_PERIODS,
    start: pd.Timestamp = DATA_START,
    with_book: bool = True,
) -> MemoryStore:
    """A store holding one clean synthetic tape per declared symbol."""
    store = MemoryStore()
    for i, symbol in enumerate(symbols):
        store.ingest(S.CHANNEL_TRADES, streaky_trades(symbol=symbol, periods=periods, start=start, seed=5 + i))
        if with_book:
            store.ingest(
                S.CHANNEL_BOOK,
                generate_book(
                    periods=book_periods,
                    start=start,
                    freq=BOOK_FREQ,
                    venue=VENUE,
                    symbol=symbol,
                    mid_price=PRICES[symbol],
                    seed=100 + i,
                ),
            )
    return store


class SpyStore:
    """Wraps a store and records every ``read`` window it is asked for.

    The holdout guard lives in ``PITLoader``, which checks *before* touching
    the store — so the strongest available proof that the guard is threaded
    through is that the store is never asked for a window that ends past the
    boundary. This records exactly that.
    """

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.reads: List[Tuple[str, str, str, pd.Timestamp, pd.Timestamp]] = []

    def list_feeds(self, channel: str):
        return self.inner.list_feeds(channel)

    def read(self, channel, venue, symbol, start, end):
        self.reads.append((channel, venue, symbol, pd.Timestamp(start), pd.Timestamp(end)))
        return self.inner.read(channel, venue, symbol, start, end)


def registered_manifest(
    tmp_path: Path,
    *,
    registered_at: Any = None,
    district: str = "D1",
) -> Path:
    """The real T-0002 manifest, with a crystallized holdout snapshot.

    ``registered_at`` defaults to the middle of the synthetic tape, so the
    holdout boundary cuts the data in half and a reader that ignored it would
    visibly return rows it should not have.
    """
    if registered_at is None:
        registered_at = DATA_START + pd.Timedelta(hours=3)
    boundary = crystallize(district, pd.Timestamp(registered_at))
    text = T0002_MANIFEST.read_text(encoding="utf-8")
    path = tmp_path / T0002_MANIFEST.name
    path.write_text(snapshot_into_manifest_text(text, boundary.to_snapshot()), encoding="utf-8")
    return path


def unregistered_manifest(tmp_path: Path) -> Path:
    """The real T-0002 manifest exactly as it sits in git: no snapshot."""
    path = tmp_path / T0002_MANIFEST.name
    path.write_text(T0002_MANIFEST.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def fake_registry() -> "Tuple[TrialRegistry, FakeMlflowClient]":
    fake = FakeMlflowClient()
    return TrialRegistry(config=TrialsConfig(), client=fake), fake


@dataclass
class CountingAuditClient:
    """A scripted step-1 client that records how often it was asked anything."""

    response: str
    prompts: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.prompts is None:
            self.prompts = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


def n_registered_runs(fake: FakeMlflowClient) -> int:
    """How many MLflow runs the fake has been asked to create."""
    return len(getattr(fake, "runs", ()) or ())


__all__ = [
    "BOOK_FREQ",
    "CountingAuditClient",
    "DATA_START",
    "PRICES",
    "SYMBOLS",
    "SpyStore",
    "T0002_MANIFEST",
    "TRADE_FREQ",
    "TRADE_PERIODS",
    "VENUE",
    "fake_registry",
    "n_registered_runs",
    "registered_manifest",
    "streaky_trades",
    "synth_store",
    "unregistered_manifest",
]
