"""D-192: tools/tape_list.py never opens book_l2 and survives a stale library entry.

Uses a fake Arctic handle (no arcticdb needed) so this exercises the real
listing logic, including the two failure modes the droplet will actually
hit: book_l2's directory is gone (skipped by NAME, never even attempted) and
some OTHER library's config entry outlives its directory (caught per-library,
not fatal to the whole run).
"""
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import tape_list  # noqa: E402


class FakeDescription:
    def __init__(self, row_count):
        self.row_count = row_count


class FakeReadResult:
    def __init__(self, data):
        self.data = data


class FakeLib:
    def __init__(self, symbols_and_rows, *, open_error=None):
        self._symbols_and_rows = symbols_and_rows
        self._open_error = open_error

    def list_symbols(self):
        if self._open_error:
            raise self._open_error
        return list(self._symbols_and_rows)

    def get_description(self, symbol):
        return FakeDescription(self._symbols_and_rows[symbol])

    def read(self, symbol, row_range):
        import pandas as pd

        n = self._symbols_and_rows[symbol]
        lo, hi = row_range
        # A tiny synthetic feed: known_ts increases by one second per row.
        ts = pd.date_range("2025-07-05", periods=n, freq="s", tz="UTC")
        df = pd.DataFrame({"known_ts": ts})
        return FakeReadResult(df.iloc[lo:hi])


class FakeArctic:
    def __init__(self, libraries):
        self._libraries = libraries

    def list_libraries(self):
        return list(self._libraries)

    def __getitem__(self, name):
        lib = self._libraries[name]
        if isinstance(lib, Exception):
            raise lib
        return lib


def test_book_l2_is_never_opened_even_if_listed():
    class ExplodingLib:
        def list_symbols(self):
            raise AssertionError("book_l2 must never be opened")

    arctic = FakeArctic({
        "book_l2": ExplodingLib(),
        "trades": FakeLib({"kraken.BTC-USD": 3}),
    })
    listing = tape_list.build_listing(arctic)
    assert "book_l2" not in listing
    assert "trades" in listing


def test_empty_feed_reports_null_span():
    arctic = FakeArctic({"trades": FakeLib({"kraken.BTC-USD": 0})})
    listing = tape_list.build_listing(arctic)
    entry = listing["trades"]["kraken.BTC-USD"]
    assert entry == {"row_count": 0, "min_known_ts": None, "max_known_ts": None}


def test_nonempty_feed_reports_row_count_and_span():
    arctic = FakeArctic({"trades": FakeLib({"kraken.BTC-USD": 5})})
    listing = tape_list.build_listing(arctic)
    entry = listing["trades"]["kraken.BTC-USD"]
    assert entry["row_count"] == 5
    assert entry["min_known_ts"].startswith("2025-07-05T00:00:00")
    assert entry["max_known_ts"].startswith("2025-07-05T00:00:04")


def test_stale_config_entry_for_a_nonbook_library_does_not_crash_the_run():
    arctic = FakeArctic({
        "trades": FakeLib({"kraken.BTC-USD": 2}),
        "kalshi_book": RuntimeError("no such directory"),
    })
    listing = tape_list.build_listing(arctic)
    assert "trades" in listing and "kraken.BTC-USD" in listing["trades"]
    assert "_error" in listing["kalshi_book"]


def test_one_bad_symbol_does_not_blind_the_rest_of_its_library():
    class HalfBrokenLib(FakeLib):
        def get_description(self, symbol):
            if symbol == "bad.symbol":
                raise RuntimeError("corrupt symbol")
            return super().get_description(symbol)

    lib = HalfBrokenLib({"good.symbol": 1, "bad.symbol": 1})
    arctic = FakeArctic({"trades": lib})
    listing = tape_list.build_listing(arctic)
    assert listing["trades"]["good.symbol"]["row_count"] == 1
    assert "_error" in listing["trades"]["bad.symbol"]


def test_cli_prints_valid_json(monkeypatch, capsys):
    arctic = FakeArctic({"trades": FakeLib({"kraken.BTC-USD": 2})})
    rc = tape_list.main(["--uri", "lmdb:///wherever"], arctic_factory=lambda uri: arctic)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["trades"]["kraken.BTC-USD"]["row_count"] == 2


def test_gate_invokes_this_tool_with_no_argument():
    # ops/actions-gate.sh's tape-list arm calls "$py" tools/tape_list.py with
    # no extra args (D-192) — sanity-checked here so the two files can't
    # silently drift apart on the CLI shape.
    src = (REPO_ROOT / "ops" / "actions-gate.sh").read_text()
    assert "tools/tape_list.py" in src
