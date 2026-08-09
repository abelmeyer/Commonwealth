"""Can this validator FAIL? Everything here runs on synthetic frames.

The real-data tests in this package skip wherever ``pyarrow`` is absent —
which includes CI (``requirements-dev.txt`` deliberately omits it, D-031).
A suite that only ever skips is not a gate, and a validator nobody has seen
fail is not evidence. So the honesty checks live HERE, on hand-built frames
with paper-computable answers, and run everywhere:

* on a book that exactly matches what each recorded order consumed, the
  measured bias is EXACTLY zero — no accidental offset baked into the metric;
* plant a simulator that shaves K bps and the harness reports ``+K``;
* plant one that pays K bps away and it reports ``−K`` (the sign convention
  is not decorative — a sign error here would hide the dangerous direction);
* plant one that fills half and the shortfall shows up;
* a crossed reconstruction is classified unclean and still counted;
* a book update stamped at the order's own ``known_ts`` stays invisible.

If any of these can be broken without a red test, the real-data numbers in
REPORT.md are decoration.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
import pytest

from costs.taker import simulate_taker_fill
from tests.costs.frames import make_book_rows, make_trade_rows, ts
from tests.fillsim_validation import harness as H

# --- the scenario -------------------------------------------------------------
#
# A book whose displayed ladder is EXACTLY what each recorded order ate, so a
# correct simulator must reproduce every realised VWAP to the last bit and the
# measured bias must be exactly 0.0 — not "small".
#
#   t=0  snapshot   bids  99.9 x 3,  99.8 x 10
#                   asks 100.0 x 2, 100.1 x 8, 100.2 x 50
#   t=15 delta      ask 100.0 removed
#   t=25 delta      ask 100.1 -> 2, ask 100.2 -> 1
#
# and three recorded marketable orders, each printing more than one row:
#
#   t=10 BUY   1.2 + 0.8 @ 100.0            -> qty 2, vwap 100.0        (1 level)
#   t=20 SELL  3.0 @ 99.9 + 2.0 @ 99.8      -> qty 5, vwap  99.86       (2 levels)
#   t=30 BUY   2.0 @ 100.1 + 1.0 @ 100.2    -> qty 3, vwap 100.133...   (2 levels)

BOOK_ROWS = [
    (0, "bid", 99.9, 3.0, True),
    (0, "bid", 99.8, 10.0, True),
    (0, "ask", 100.0, 2.0, True),
    (0, "ask", 100.1, 8.0, True),
    (0, "ask", 100.2, 50.0, True),
    (15, "ask", 100.0, 0.0, False),
    (25, "ask", 100.1, 2.0, False),
    (25, "ask", 100.2, 1.0, False),
]

TRADE_ROWS = [
    (10, "buy", 100.0, 1.2),
    (10, "buy", 100.0, 0.8),
    (20, "sell", 99.9, 3.0),
    (20, "sell", 99.8, 2.0),
    (30, "buy", 100.1, 2.0),
    (30, "buy", 100.2, 1.0),
]

EXPECTED_VWAPS = [100.0, (3 * 99.9 + 2 * 99.8) / 5, (2 * 100.1 + 1 * 100.2) / 3]


@pytest.fixture
def book():
    return make_book_rows(BOOK_ROWS)


@pytest.fixture
def trades():
    return make_trade_rows(TRADE_ROWS)


# --- planted-bias stand-ins ---------------------------------------------------


@dataclass(frozen=True)
class _StubFill:
    vwap: Optional[float]
    filled_size: float
    unfilled_size: float
    levels_walked: int
    slippage_bps: Optional[float]


def shaving_simulator(bps: float):
    """A simulator that quotes itself ``bps`` better than the truth.

    Positive ``bps`` = flatters the backtest (buys cheaper, sells dearer) —
    exactly the failure mode this track exists to catch.
    """

    def _sim(book_df, *, side, size, decision_ts, validate=True):
        real = simulate_taker_fill(
            book_df, side=side, size=size, decision_ts=decision_ts, validate=validate
        )
        if real.vwap is None:
            return real
        improved = real.vwap * (1.0 - H.side_sign(side) * bps / 1e4)
        return _StubFill(
            vwap=improved,
            filled_size=real.filled_size,
            unfilled_size=real.unfilled_size,
            levels_walked=real.levels_walked,
            slippage_bps=real.slippage_bps,
        )

    return _sim


def half_filling_simulator(book_df, *, side, size, decision_ts, validate=True):
    """A simulator that only ever finds half the displayed depth."""
    real = simulate_taker_fill(
        book_df, side=side, size=size, decision_ts=decision_ts, validate=validate
    )
    return _StubFill(
        vwap=real.vwap,
        filled_size=size / 2.0,
        unfilled_size=size / 2.0,
        levels_walked=real.levels_walked,
        slippage_bps=real.slippage_bps,
    )


# --- the checks ---------------------------------------------------------------


def test_default_simulator_is_the_real_one():
    """Nobody gets to leave a stub wired in as the default: measuring with the
    default and measuring with an explicit ``simulate_taker_fill`` must agree
    row for row, and disagree with a planted stub."""
    book = make_book_rows(BOOK_ROWS)
    trades = make_trade_rows(TRADE_ROWS)
    pd.testing.assert_frame_equal(
        H.measure(book, trades), H.measure(book, trades, simulate=simulate_taker_fill)
    )
    with pytest.raises(AssertionError):
        pd.testing.assert_frame_equal(
            H.measure(book, trades), H.measure(book, trades, simulate=shaving_simulator(1.0))
        )


def test_sweeps_reassemble_the_orders_not_the_prints(trades):
    sweeps = H.build_sweeps(trades)
    assert len(sweeps) == 3, "six prints are three marketable orders"
    assert list(sweeps["n_prints"]) == [2, 2, 2]
    assert list(sweeps["n_prices"]) == [1, 2, 2]
    assert list(sweeps["qty"]) == pytest.approx([2.0, 5.0, 3.0])
    assert list(sweeps["actual_vwap"]) == pytest.approx(EXPECTED_VWAPS)


def test_unbiased_simulator_measures_exactly_zero(book, trades):
    """The metric has no baked-in offset — on a book that matches reality the
    answer is 0.0 exactly, so any nonzero reading on real data is real."""
    measured = H.measure(book, trades)
    assert len(measured) == 3
    assert measured["clean_book"].all()
    assert measured["two_sided"].all()
    assert list(measured["sim_vwap"]) == pytest.approx(EXPECTED_VWAPS)
    assert list(measured["levels_walked"]) == [1, 2, 2]
    assert measured["fill_shortfall"].max() == pytest.approx(0.0)
    assert measured["optimism_bps"].abs().max() == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("planted", [0.5, 5.0, 25.0])
def test_planted_optimism_is_reported_with_the_right_sign(book, trades, planted):
    measured = H.measure(book, trades, simulate=shaving_simulator(planted))
    assert measured["optimism_bps"].tolist() == pytest.approx([planted] * 3, rel=1e-6)
    report = H.summarize("SYNTH", measured)
    assert report.clean_median_optimism_bps == pytest.approx(planted, rel=1e-6)
    assert report.clean_pct_optimistic == pytest.approx(100.0)


@pytest.mark.parametrize("planted", [0.5, 5.0, 25.0])
def test_planted_pessimism_reports_negative(book, trades, planted):
    """A conservative simulator must NOT read as optimistic. If the sign
    convention were inverted, the dangerous direction would look safe."""
    measured = H.measure(book, trades, simulate=shaving_simulator(-planted))
    assert measured["optimism_bps"].tolist() == pytest.approx([-planted] * 3, rel=1e-6)
    report = H.summarize("SYNTH", measured)
    assert report.clean_median_optimism_bps == pytest.approx(-planted, rel=1e-6)
    assert report.clean_pct_optimistic == pytest.approx(0.0)


def test_planted_depth_shortfall_is_reported(book, trades):
    measured = H.measure(book, trades, simulate=half_filling_simulator)
    assert measured["fill_shortfall"].tolist() == pytest.approx([0.5] * 3)
    assert H.summarize("SYNTH", measured).clean_full_fill_pct == pytest.approx(0.0)


def test_crossed_reconstruction_is_flagged_and_kept():
    """A crossed book is a book that never existed. It must be visible in the
    output, not silently dropped — dropping it is how a corrupt pipeline
    reports a clean spread (``costs.calibrate`` line 114 does exactly that)."""
    crossed_book = make_book_rows(
        [
            (0, "bid", 100.5, 1.0, True),   # stale bid left above...
            (0, "ask", 100.1, 5.0, True),   # ...the live ask
        ]
    )
    crossed_trades = make_trade_rows([(10, "buy", 100.3, 1.0)])
    measured = H.measure(crossed_book, crossed_trades)

    assert len(measured) == 1, "the crossed sweep is still counted"
    row = measured.iloc[0]
    assert row["two_sided"]
    assert not row["clean_book"]
    assert not row["trade_inside_touch"], "the venue traded where the book says it could not"

    report = H.summarize("SYNTH", measured)
    assert report.n_sweeps == 1 and report.n_clean == 0
    assert report.verdict == H.VERDICT_NOT_VALIDATABLE
    assert np.isnan(report.clean_median_optimism_bps)
    # ...but the as-shipped number is still reported, because that is what a
    # backtest would actually have consumed.
    assert not np.isnan(report.shipped_median_optimism_bps)


def test_book_update_at_the_orders_own_timestamp_is_invisible():
    """Two-timestamp rule (SPEC §5). A delta stamped in the same nanosecond as
    the print must not reach the simulator: on a real feed that update can be
    the venue reporting the very consumption we are predicting."""
    leaky_book = make_book_rows(
        BOOK_ROWS + [(10, "ask", 99.0, 100.0, False)]  # a far better ask, at t=10
    )
    trades = make_trade_rows([(10, "buy", 100.0, 1.2), (10, "buy", 100.0, 0.8)])
    measured = H.measure(leaky_book, trades)

    assert len(measured) == 1
    assert measured.iloc[0]["sim_vwap"] == pytest.approx(100.0), (
        "the 99.0 ask arrived with the print and must not have been walked"
    )
    assert measured.iloc[0]["optimism_bps"] == pytest.approx(0.0, abs=1e-12)


def test_recorder_outages_never_bridge_a_reconstruction():
    """A trade on the far side of a recorder gap must not be scored against a
    stale pre-gap book. ``fixtures/real/`` has a ~50.6 h gap in it (D-099)."""
    gapped_book = make_book_rows(
        [
            (0, "bid", 99.9, 3.0, True),
            (0, "ask", 100.0, 2.0, True),
            (10_000, "bid", 50.0, 3.0, True),   # a whole new regime, post-outage
            (10_000, "ask", 50.1, 2.0, True),
        ]
    )
    trades = make_trade_rows([(5_000, "buy", 100.0, 1.0)])  # inside the gap

    segments = H.coverage_segments(gapped_book)
    assert len(segments) == 2, "the outage splits coverage in two"
    assert H.measure(gapped_book, trades).empty, (
        "a trade inside a recording gap is unscoreable, not scoreable against stale data"
    )


def test_the_real_data_gate_cannot_take_the_self_tests_down_with_it():
    """Regression lock on a bug this package actually shipped for one commit.

    The ``pyarrow`` gate started life in ``conftest.py``. A conftest that
    raises — and ``pytest.importorskip`` raises — aborts collection for the
    WHOLE directory, so a machine without the optional parquet reader (which
    is every CI runner, D-031) lost these honesty checks entirely AND went
    red instead of skipping.

    Two properties keep that from coming back: the conftest imports nothing
    that can fail, and this module imports nothing gated.
    """
    import ast
    import pathlib

    package = pathlib.Path(__file__).parent

    conftest = ast.parse((package / "conftest.py").read_text())
    top_level_imports = set()
    for node in conftest.body:
        if isinstance(node, ast.Import):
            top_level_imports.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            top_level_imports.add((node.module or "").split(".")[0])
    assert top_level_imports <= {"pytest", "__future__"}, (
        f"conftest.py must import nothing that can fail at collection; got "
        f"{sorted(top_level_imports)}"
    )
    for node in ast.walk(conftest):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", None)
            assert name not in ("importorskip", "skip"), (
                "a skip inside conftest.py skips the entire directory, self-tests included"
            )

    this_module = ast.parse(pathlib.Path(__file__).read_text())
    gated = [
        node
        for node in this_module.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and getattr(node.value.func, "id", "") == "require_real_fixtures"
    ]
    assert not gated, "the self-tests must never be gated on real data"


def test_verdict_thresholds_are_the_documented_ones():
    """Both branches of the verdict, exercised directly on a built frame so the
    rule is tested rather than merely declared."""

    def frame(n_clean: int, n_dirty: int) -> pd.DataFrame:
        rows = []
        for i in range(n_clean + n_dirty):
            clean = i < n_clean
            rows.append(
                {
                    "known_ts": ts(i), "book_staleness_s": 0.01,
                    "side": "buy", "qty": 1.0, "notional_usd": 100.0,
                    "n_prints": 1, "n_prices": 1, "actual_vwap": 100.0, "sim_vwap": 100.0,
                    "best_bid": 99.9, "best_ask": 100.1 if clean else 99.8,
                    "mid": 100.0, "n_bid_levels": 1, "n_ask_levels": 1,
                    "two_sided": True, "clean_book": clean, "trade_inside_touch": clean,
                    "levels_walked": 1, "filled": 1.0, "fill_shortfall": 0.0,
                    "sim_slippage_bps": 0.0, "actual_slippage_bps": 0.0,
                    "optimism_bps": 0.0,
                }
            )
        return pd.DataFrame(rows)

    assert H.summarize("A", frame(150, 10)).verdict == H.VERDICT_VALIDATED
    # enough clean rows, but they are a minority of the symbol's orders
    assert H.summarize("B", frame(150, 400)).verdict == H.VERDICT_NOT_VALIDATABLE
    # a clean majority, but too few to median honestly
    assert H.summarize("C", frame(99, 1)).verdict == H.VERDICT_NOT_VALIDATABLE
    assert H.MIN_CLEAN_FRACTION == 0.50 and H.MIN_CLEAN_SWEEPS == 100
