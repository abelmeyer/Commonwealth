"""Phase 2 acceptance: the taker fill simulator against held-out real fills.

Every number asserted here was MEASURED from ``fixtures/real/`` and is
recorded so that it cannot drift unnoticed. The measurement is a pure function
of committed parquet (the same property ``tests/calibration`` relies on), so
these are exact regression locks, not tolerances chosen to be comfortable.

These tests are TRIPWIRES IN BOTH DIRECTIONS. If the fixture is re-exported or
the recorder is fixed, they fail — and the failure message says so, because
"the data got better" is a thing a reviewer must be told, not something a
suite should absorb silently.

They SKIP without ``pyarrow``, which includes CI (D-031). See
``test_harness_selftest.py`` for the always-running proof that this validator
can fail at all.
"""
from __future__ import annotations

import pandas as pd
import pytest

from tests.fillsim_validation import harness as H
from tests.fillsim_validation.gate import require_real_fixtures

require_real_fixtures()

#: Measured 2026-08-09 on ``fixtures/real/`` (D-096) at commit-time HEAD.
#: `clean` = the reconstructed book was two-sided and uncrossed, i.e. a book
#: that could actually have existed on the venue.
RECORDED = {
    "BTC-USD": {"n_sweeps": 677, "n_clean": 80, "verdict": H.VERDICT_NOT_VALIDATABLE},
    "ETH-USD": {"n_sweeps": 330, "n_clean": 6, "verdict": H.VERDICT_NOT_VALIDATABLE},
    "SOL-USD": {"n_sweeps": 252, "n_clean": 248, "verdict": H.VERDICT_VALIDATED},
}

_CHANGED = (
    "\n\nThis is a PRE-REGISTERED measurement, not a tuning knob. If the fixture "
    "was re-exported or the recorder's book stream was fixed, that is good news "
    "and this test is doing its job: re-run "
    "`python -m tests.fillsim_validation.harness`, update RECORDED and "
    "REPORT.md together, and say in the PR which way the bias moved."
)


@pytest.mark.parametrize("symbol", sorted(RECORDED))
def test_recorded_verdict_still_holds(reports, symbol):
    report = reports[symbol]
    expected = RECORDED[symbol]
    assert report.n_sweeps == expected["n_sweeps"], f"{symbol} sweep count moved.{_CHANGED}"
    assert report.n_clean == expected["n_clean"], f"{symbol} clean count moved.{_CHANGED}"
    assert report.verdict == expected["verdict"], f"{symbol} verdict moved.{_CHANGED}"


def test_sol_is_the_only_validatable_symbol(reports):
    """The charter's instruction, made mechanical: a symbol whose book cannot
    be coherently reconstructed for a majority of its orders is reported NOT
    VALIDATABLE rather than averaged in with one that can."""
    validated = {s for s, r in reports.items() if r.verdict == H.VERDICT_VALIDATED}
    assert validated == {"SOL-USD"}, (
        f"expected only SOL-USD to be validatable, got {sorted(validated)}.{_CHANGED}"
    )


def test_on_a_coherent_book_the_simulator_is_exact(reports):
    """The central positive claim. Where the reconstructed book could really
    have existed, ``simulate_taker_fill`` reproduces the realised VWAP of 248
    genuine Kraken orders to floating-point noise — zero optimism, and not one
    order simulated better than it actually traded.

    This is what isolates the finding: the fill *model* is not what is wrong.
    """
    sol = reports["SOL-USD"]
    assert sol.n_clean == 248
    assert abs(sol.clean_median_optimism_bps) < 1e-9
    assert abs(sol.clean_max_optimism_bps) < 1e-9, (
        "not one of the 248 clean SOL-USD orders may simulate better than it traded"
    )
    assert sol.clean_pct_optimistic == pytest.approx(0.0)
    assert sol.clean_full_fill_pct == pytest.approx(100.0)


def test_the_recorded_side_really_is_the_aggressor_side(measured):
    """The assumption every sign in this report rests on.

    ``costs/maker.py`` documents that the recorder stores each trade's
    *aggressor* side. If it were the maker side instead, every buy/sell here
    would be inverted and "optimistic" would name the safe direction — the
    worst possible failure for a track whose deliverable is a direction.

    Checked against the data rather than the docstring: a taker buy lifts the
    offer, so it must print at or above the mid, and a taker sell at or below.
    On the SOL-USD clean sample the median realised slippage against the
    reconstructed mid is a solidly positive +0.69 bps — about half its ~1.38
    bps spread, i.e. exactly one half-spread paid, on both sides. A flipped
    convention would put it at −0.69.
    """
    sol = measured["SOL-USD"]
    clean = sol[sol["clean_book"]]
    assert clean["actual_slippage_bps"].median() > 0.5, (
        "takers must pay the spread; a negative median would mean the recorded "
        "side is the maker's and every direction in this report is inverted"
    )
    for side in ("buy", "sell"):
        per_side = clean[clean["side"] == side]["actual_slippage_bps"]
        assert per_side.median() > 0.0, f"{side} aggressors must pay, not earn, the spread"


def test_the_as_shipped_pipeline_is_materially_optimistic(reports):
    """THE FINDING. Fed the committed fixture through the project's own
    reconstruction — which is exactly what a backtest does — the simulator
    fills BTC-USD and ETH-USD orders at prices better than the venue really
    gave, on the large majority of orders, in the direction that flatters
    every backtest.

    Asserted as a floor, not a band: if it ever gets worse this test still
    passes, and the REPORT.md number is what a reader should trust. It fails
    if the bias is fixed — see ``_CHANGED``.
    """
    for symbol in ("BTC-USD", "ETH-USD"):
        report = reports[symbol]
        assert report.shipped_median_optimism_bps > 4.0, (
            f"{symbol} median optimism was measured at "
            f"{report.shipped_median_optimism_bps:+.3f} bps.{_CHANGED}"
        )
        assert report.shipped_pct_optimistic > 70.0, (
            f"{symbol} had {report.shipped_pct_optimistic:.1f}% of orders simulated "
            f"better than they traded.{_CHANGED}"
        )
    # ...and the direction is what matters: essentially none of it is pessimism.
    assert reports["BTC-USD"].shipped_mean_optimism_bps > 0
    assert reports["ETH-USD"].shipped_mean_optimism_bps > 0


def test_optimism_dwarfs_the_spread_the_model_charged_at_the_time(reports):
    """Scale check, against the frozen history. When this finding landed,
    ``DEFAULT_ASSET_PARAMS`` shipped a measured spread of 0.0154 bps for
    BTC-USD and 0.0523 bps for ETH-USD (Amendment 4) — and the measured
    optimism was two to three orders of magnitude larger than that entire
    spread term, i.e. larger than the envelope it was supposed to sit inside.
    That scale mismatch is what made those values non-adoptable and drove
    RULES Amendment 5 (D-117), which reverted BTC/ETH to the pre-registered
    guesses. The then-shipped values are frozen here so the finding's
    magnitude stays checkable; the guess now shipped (2.0 / 3.0 bps) is the
    right order of magnitude but does NOT fully cover the optimism either —
    the real fix is the recorder book stream (D-114 / turning-point B4), and
    the shipped-spread relationship is pinned by the book-health suite.
    """
    then_shipped = {"BTC-USD": 0.015448560541525316, "ETH-USD": 0.05231753605327444}

    for symbol in ("BTC-USD", "ETH-USD"):
        modelled = then_shipped[symbol]
        measured = reports[symbol].shipped_median_optimism_bps
        assert measured > 50 * modelled, (
            f"{symbol}: optimism {measured:+.3f} bps vs then-shipped spread "
            f"{modelled:.4f} bps.{_CHANGED}"
        )


def test_the_finding_is_not_an_artifact_of_the_strict_prior_cutoff(real_frames):
    """The obvious reviewer attack: does the bias come from reconstructing at
    ``known_ts - 1ns`` instead of ``known_ts``?

    No. Re-measuring BTC-USD with a zero offset — which admits every book
    update stamped in the same nanosecond as the print, and is therefore the
    MOST generous cutoff available — moves the median optimism by well under a
    basis point. The bias is in the book, not in the clock.
    """
    book_df, trades_df = real_frames["BTC-USD"]
    inclusive = H.summarize(
        "BTC-USD", H.measure(book_df, trades_df, decision_offset=pd.Timedelta(0))
    )
    strict = H.summarize("BTC-USD", H.measure(book_df, trades_df))
    assert inclusive.shipped_median_optimism_bps > 4.0
    assert abs(
        inclusive.shipped_median_optimism_bps - strict.shipped_median_optimism_bps
    ) < 1.0


def test_what_this_validation_does_NOT_cover(reports):
    """Scope, asserted so that "VALIDATED" cannot be over-read.

    SOL-USD is validated for *small marketable orders against the touch*:
    median order ~$60, 95th percentile ~$4.4k, and the deepest walk in the
    whole clean sample reached 3 price levels. The multi-level walk at
    institutional size — the regime where a taker cost model earns its keep —
    is NOT exercised by this fixture, and no claim here should be read as
    covering it.
    """
    sol = reports["SOL-USD"]
    assert sol.clean_median_notional_usd < 500
    assert sol.clean_p95_notional_usd < 10_000
    assert sol.clean_max_levels_walked <= 3
    # Only a handful of the validated orders walked past one price at all.
    assert sol.clean_n_multi_price < 0.10 * sol.n_clean

    # And the book was fresh when we asked: this is not a staleness artifact.
    for report in reports.values():
        assert report.clean_median_staleness_s < 1.0
