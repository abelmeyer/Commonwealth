"""Load committed recorded-frame fixtures for :mod:`costs.calibrate`.

Kept separate from ``costs/calibrate.py`` so the estimator has no parquet
dependency at import time — only calling ``load_recorded_frames`` touches
``pyarrow``, matching the ``pytest.importorskip`` pattern already used for
other parquet-backed tests (``tests/tools/test_archive_store.py``).

Track V (D-096, D-098 parallel-tracks doc): ``fixtures/real/`` holds real
recorded Kraken spot data, one ``book_l2``/``trades`` parquet pair per
symbol, named ``{channel}__{venue}.{symbol}.parquet``.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURES_DIR = REPO_ROOT / "fixtures" / "real"

VENUE = "KRAKEN"
SYMBOLS: tuple[str, ...] = ("BTC-USD", "ETH-USD", "SOL-USD")


def load_recorded_frames(
    symbol: str,
    *,
    venue: str = VENUE,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load one symbol's committed ``book_l2`` + ``trades`` frames.

    Returns ``(book_df, trades_df)``, unvalidated (``calibrate_asset_params``
    validates on entry). Raises ``FileNotFoundError`` if the fixture is
    missing — never silently substitutes synthetic data.
    """
    book_path = fixtures_dir / f"book_l2__{venue}.{symbol}.parquet"
    trades_path = fixtures_dir / f"trades__{venue}.{symbol}.parquet"
    if not book_path.exists() or not trades_path.exists():
        raise FileNotFoundError(f"missing fixture for {symbol}: {book_path} / {trades_path}")
    book_df = pd.read_parquet(book_path)
    trades_df = pd.read_parquet(trades_path)
    return book_df, trades_df
