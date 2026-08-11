"""The holdout boundary, threaded from the manifest to every store read.

This is the file to break if the guard ever comes loose. Everything else the
entry point does is convenience; this is the correctness property. RULES §1
says the locked holdout "must never be loaded, plotted, summarized, or
referenced by any research, sweep, Mentor, or LLM before a tribute's single
final judgment run", and D-120 made that enforceable at the reader. These
tests assert the funnel actually goes through that reader.
"""
from __future__ import annotations

import dataclasses

import pandas as pd
import pytest

from cornucopia.recorder import schemas as S
from holdout import HoldoutBoundary, HoldoutReachError, crystallize
from tests.funnel.gauntlet_rig import (
    DATA_START,
    SpyStore,
    fake_registry,
    registered_manifest,
    synth_store,
    unregistered_manifest,
)

from funnel.assembly import plan
from funnel.data import (
    DataUnavailable,
    LoadedData,
    load_for_tribute,
    parse_horizon,
    readable_window,
)


def _plan(tmp_path, **kwargs):
    manifest = kwargs.pop("manifest", None) or registered_manifest(tmp_path)
    store = kwargs.pop("store", None) or SpyStore(synth_store())
    registry = kwargs.pop("registry", None) or fake_registry()[0]
    return plan(manifest, store=store, registry=registry, **kwargs), store


# ---------------------------------------------------------------------------
# The boundary reaches the reader
# ---------------------------------------------------------------------------


def test_the_loader_the_sweep_reads_through_is_clamped_to_the_manifest_boundary(tmp_path):
    """The loader is built ``for_tribute``, so it carries a real boundary.

    An unclamped ``PITLoader(store)`` would serve holdout-dated rows to anyone
    who asked (red-team H2). There is no path in ``funnel.data`` that builds
    one, and this pins that the object actually used is the clamped kind.
    """
    run_plan, _ = _plan(tmp_path)
    boundary = run_plan.data.loader.holdout
    assert isinstance(boundary, HoldoutBoundary)
    assert boundary.district == "D1"
    assert boundary.forward_boundary == DATA_START + pd.Timedelta(hours=3)


def test_no_store_read_ever_ends_past_the_forward_boundary(tmp_path):
    """The store is never even ASKED for holdout-dated rows.

    The guard fires before the store is touched, so the strongest observable
    proof is the store's own call log: every window it saw ends at or before
    the crystallized boundary.
    """
    run_plan, store = _plan(tmp_path)
    boundary = run_plan.data.loader.holdout.forward_boundary
    assert store.reads, "the plan read nothing at all — this test would pass vacuously"
    for channel, venue, symbol, start, end in store.reads:
        assert end <= boundary, f"{channel} {venue}.{symbol} was read out to {end}"


def test_rows_recorded_after_the_boundary_never_reach_the_frames(tmp_path):
    """The tape extends past the boundary; the frames must not.

    The fixture registers the tribute one hour into a 2.5-hour tape precisely
    so that a reader ignoring the boundary would visibly hand back more rows.
    """
    run_plan, _ = _plan(tmp_path)
    boundary = run_plan.data.loader.holdout.forward_boundary
    assert run_plan.data.frames, "no frames were loaded"
    for channel, frame in run_plan.data.frames.items():
        assert frame[S.KNOWN_TS].max() <= boundary, channel

    # And the tape really does continue past it, so the assertion above is a
    # constraint rather than a coincidence.
    raw = synth_store().read(
        S.CHANNEL_TRADES, "KRAKEN", "BTC-USD", DATA_START, DATA_START + pd.Timedelta(days=1)
    )
    assert raw[S.KNOWN_TS].max() > boundary


def test_an_unregistered_manifest_cannot_be_run_at_all(tmp_path):
    """No snapshot, no run. The manifest in git carries none by design."""
    with pytest.raises(HoldoutReachError) as exc:
        _plan(tmp_path, manifest=unregistered_manifest(tmp_path))
    assert "holdout_snapshot" in str(exc.value)
    assert "Register the tribute" in str(exc.value)


def test_an_explicit_data_end_past_the_boundary_is_refused_not_clamped(tmp_path):
    """Asking for holdout data is refused; it is never quietly trimmed.

    A silent clamp would return a result and teach the operator that the
    request was fine — which is exactly how a near-miss becomes a habit.
    """
    manifest = registered_manifest(tmp_path)
    with pytest.raises(HoldoutReachError) as exc:
        _plan(tmp_path, manifest=manifest, data_end="2026-08-06T00:00:00Z")
    assert "forward holdout boundary" in str(exc.value)


def test_the_default_end_is_the_boundary_itself(tmp_path):
    """"Everything readable" is not a holdout request, and is allowed."""
    run_plan, _ = _plan(tmp_path)
    window = run_plan.data.window
    assert window.end == run_plan.data.loader.holdout.forward_boundary
    assert "holdout boundary" in window.end_source


# ---------------------------------------------------------------------------
# Windows the boundary cannot default
# ---------------------------------------------------------------------------


def test_a_district_with_only_locked_intervals_demands_an_explicit_window():
    """D2's holdout is an interval, not a forward boundary — there is no default.

    Refusing is the only honest option: a made-up end date would be a
    researcher choosing their own window, which is what a pre-registration
    exists to prevent.
    """
    snapshot = crystallize("D2", "2026-08-05T00:00:00Z").to_snapshot()
    frontmatter = {"id": "T-9999", "holdout_snapshot": snapshot}
    with pytest.raises(ValueError) as exc:
        readable_window(frontmatter)
    assert "--data-end" in str(exc.value)


def test_a_window_overlapping_a_locked_interval_is_refused():
    snapshot = crystallize("D2", "2026-08-05T00:00:00Z").to_snapshot()
    frontmatter = {"id": "T-9999", "holdout_snapshot": snapshot}
    with pytest.raises(HoldoutReachError):
        readable_window(
            frontmatter, start="2024-01-01T00:00:00Z", end="2024-08-01T00:00:00Z"
        )


# ---------------------------------------------------------------------------
# What the window means for the purge
# ---------------------------------------------------------------------------


def test_horizon_is_converted_to_bars_on_the_event_clock(tmp_path):
    """SPEC §8 step 2's purge is measured in rows; the manifest declares wall clock.

    The fixture prints one trade per symbol every 30s across three symbols, so
    the busiest five minutes holds 3 x 10 = 30 rows — the conservative count
    the purge is built from.
    """
    run_plan, _ = _plan(tmp_path)
    assert run_plan.label_horizon_bars == 30
    assert "5m" in run_plan.horizon_note
    assert "conservative" in run_plan.horizon_note


def test_the_purge_is_measured_on_the_busiest_window_not_a_typical_one(tmp_path):
    """Under-purging leaks; over-purging only costs data. So: the busiest window.

    A tape with one dense burst is exactly the case a median-gap conversion
    gets wrong, and it gets it wrong in the leaking direction.
    """
    calm = pd.date_range("2026-01-01T00:00:00Z", periods=5000, freq="60s")
    burst = pd.date_range("2026-01-02T00:00:00Z", periods=400, freq="1s")
    data = _loaded(calm.append(burst))

    bars, note = data.horizon_in_bars("5m")
    assert 300 <= bars <= 310, "the busiest five minutes is the 1-second burst"
    assert "busiest" in note

    # The contrast: the typical gap on this tape is a minute, so a
    # spacing-based conversion would have purged about five rows — sixty times
    # too few, and every one of those missing rows is a label overlapping the
    # test fold. That is the direction that leaks.
    assert data.median_spacing() == pd.Timedelta(seconds=60)


def test_a_label_that_swallows_the_sample_disables_the_purge_rather_than_shortening_it():
    """Refusing to purge at all is visible; a quietly shortened purge is not.

    ``MAX_LABEL_SHARE`` is where the pre-registered five-fold purged CV stops
    meaning anything — past it the "test" rows are whatever survived purging.
    """
    short = pd.date_range("2026-01-01T00:00:00Z", periods=200, freq="1s")
    data = _loaded(short)

    bars, note = data.horizon_in_bars("5m")  # 5 minutes over a 200-second tape
    assert bars is None
    assert "NOT_RUN" in note
    assert "of the whole sample" in note


def test_a_disabled_purge_is_visible_in_the_plan(tmp_path):
    run_plan, _ = _plan(tmp_path)
    disabled = dataclasses.replace(
        run_plan, label_horizon_bars=None, horizon_note="disabled for this test"
    )
    assert "purged CV (step 2): NOT RUN" in disabled.describe()
    assert disabled.sweep_runner()._label_horizon_bars is None


def _loaded(index):
    """A :class:`LoadedData` carrying only the clock — enough for the purge maths."""
    return LoadedData(
        frames={},
        window=readable_window(
            {"holdout_snapshot": crystallize("D1", DATA_START).to_snapshot()}
        ),
        loader=None,
        rows={},
        known_ts=pd.DatetimeIndex(index),
    )


def test_horizon_parsing_rejects_what_it_cannot_read():
    assert parse_horizon("5m") == pd.Timedelta(minutes=5)
    assert parse_horizon("8h") == pd.Timedelta(hours=8)
    with pytest.raises(ValueError):
        parse_horizon("soon")


# ---------------------------------------------------------------------------
# The universe is not silently narrowed
# ---------------------------------------------------------------------------


def test_a_missing_symbol_stops_the_run_rather_than_shrinking_the_universe(tmp_path):
    """Trading two of three declared symbols is a claim nobody registered."""
    store = synth_store(symbols=("BTC-USD", "ETH-USD"))
    with pytest.raises(DataUnavailable) as exc:
        _plan(tmp_path, store=store)
    assert "SOL-USD" in str(exc.value)


def test_an_empty_signal_channel_stops_the_run(tmp_path):
    """A window with no trade prints has nothing to judge."""
    manifest = registered_manifest(tmp_path, registered_at=DATA_START - pd.Timedelta(days=30))
    with pytest.raises(DataUnavailable) as exc:
        _plan(tmp_path, manifest=manifest)
    assert "trades" in str(exc.value)


def test_load_for_tribute_refuses_without_a_snapshot(tmp_path):
    """The loader-level refusal, independent of the CLI's ordering."""
    frontmatter = {"id": "T-0002", "district": "D1"}
    with pytest.raises(HoldoutReachError):
        load_for_tribute(
            synth_store(),
            frontmatter,
            channels=(S.CHANNEL_TRADES,),
            symbols=("BTC-USD",),
            window=readable_window(
                {"holdout_snapshot": crystallize("D1", DATA_START).to_snapshot()}
            ),
        )
