"""Regression test for D-094: the writer must not accumulate versions.

NOTE (D-088): this module needs ``arcticdb``, which CI deliberately does not
install (D-031), so it SKIPS on the merge gate. Run it by hand when touching
``cornucopia/recorder/storage.py``. A green CI says nothing about this file.

The bug this guards against is invisible to every functional test — data reads
back correctly either way. It only shows up as bytes on disk growing with the
number of WRITES rather than the amount of data, which is what filled the
droplet twice.
"""
import subprocess, sys, tempfile, shutil
from pathlib import Path
import numpy as np, pandas as pd, pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
pytest.importorskip("arcticdb")
from cornucopia.recorder import schemas as S
from cornucopia.recorder.storage import ArcticWriter

ROWS = 200

def _batch(i):
    t0 = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(seconds=5 * i)
    ts = pd.date_range(t0, periods=ROWS, freq="20ms", tz="UTC")
    return pd.DataFrame({
        S.VENUE: "KRAKEN", S.SYMBOL: "SOL-USD",
        S.EVENT_TS: ts, S.KNOWN_TS: ts, S.EVENT_TS_IMPUTED: False,
        S.SIDE: np.where(np.arange(ROWS) % 2, "bid", "ask"),
        S.PRICE: 150.0 + np.arange(ROWS) % 25,
        S.SIZE: 1.0 + np.arange(ROWS) % 99,
        S.IS_SNAPSHOT: False,
    })

def _bytes(p):
    return int(subprocess.run(["du","-sb",str(p)],capture_output=True,text=True).stdout.split()[0])

def test_bytes_per_row_does_not_grow_with_append_count():
    """Write the same total rows in few vs many appends; per-row cost must stay
    comparable. Without pruning this ratio grows without bound (measured 4.4x at
    2,000 appends and ~60x on the live store)."""
    def cost(n_appends, rows_each):
        tmp = Path(tempfile.mkdtemp(prefix="prune_"))
        try:
            w = ArcticWriter(f"lmdb://{tmp}")
            for i in range(n_appends):
                b = _batch(i)
                w.write(S.CHANNEL_BOOK, b.iloc[:rows_each])
            return _bytes(tmp) / (n_appends * rows_each)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    few = cost(20, 200)     # 4,000 rows in 20 appends
    many = cost(200, 20)    # 4,000 rows in 200 appends
    print(f"\n  20 appends x200 rows: {few:.1f} B/row")
    print(f"  200 appends x20 rows: {many:.1f} B/row   ratio {many/few:.1f}x")
    assert many / few < 12, (
        f"per-row cost grew {many/few:.1f}x with a 10x increase in append count "
        f"({few:.0f} -> {many:.0f} B/row) — versions are accumulating again"
    )

def test_only_one_version_survives_repeated_appends():
    import arcticdb
    tmp = Path(tempfile.mkdtemp(prefix="prune2_"))
    try:
        w = ArcticWriter(f"lmdb://{tmp}")
        for i in range(25):
            w.write(S.CHANNEL_BOOK, _batch(i))
        lib = arcticdb.Arctic(f"lmdb://{tmp}")[S.CHANNEL_BOOK]
        versions = lib.list_versions("KRAKEN.SOL-USD")
        print(f"\n  versions retained after 25 appends: {len(versions)}")
        assert len(versions) == 1, f"expected 1 live version, found {len(versions)}"
        # and the data is all still there
        assert len(lib.read("KRAKEN.SOL-USD").data) == 25 * ROWS
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
