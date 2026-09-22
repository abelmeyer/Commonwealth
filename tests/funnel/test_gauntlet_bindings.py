"""The binding is wiring, not authorship — these tests are what makes that true.

``funnel.bindings`` is the only place a tribute id becomes Python, and the two
things it carries that could drift from the pre-registration are the
registered parameter point and the declared universe. Both are checked against
the manifest file on disk, so an edit to either document fails here rather
than quietly changing what the gauntlet runs.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from cornucopia.recorder import schemas as S
from districts.d2.schemas import CHANNEL_D2_BARS
from gamemaker.plateau import SPAN
from tests.funnel.gauntlet_rig import T0002_MANIFEST
from tools import lint_manifests as linter

from funnel.bindings import BINDINGS, UNBOUND, NoBindingError, binding_for, per_symbol


@pytest.fixture
def t0002_frontmatter():
    return linter.parse_frontmatter(T0002_MANIFEST.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# The binding agrees with the document
# ---------------------------------------------------------------------------


def test_the_registered_parameters_still_appear_in_the_manifest(t0002_frontmatter):
    """The drift alarm.

    ``registered_params`` is a transcription of a sentence in the manifest's
    ``entry_rules``. If someone re-registers the hypothesis at a different
    window or threshold and forgets the binding, the sweep would silently run
    a different strategy than the one pre-registered — so the transcription is
    pinned against the sentence.
    """
    binding = binding_for(t0002_frontmatter)
    rules = t0002_frontmatter["entry_rules"]
    assert "window (20)" in rules
    assert "threshold (0.6)" in rules
    assert binding.registered_params == {"window": 20.0, "threshold": 0.6}


def test_the_binding_matches_the_declared_universe_and_implementation(t0002_frontmatter):
    binding = binding_for(t0002_frontmatter)
    assert binding.universe_key == t0002_frontmatter["universe"]
    assert binding.symbols == ("BTC-USD", "ETH-USD", "SOL-USD")
    # The manifest names its implementation file; the binding imports that
    # module. Compared on the module path both spellings share.
    assert "tributes/microstructure/order_flow_imbalance.py" in t0002_frontmatter[
        "entry_rules"
    ]
    assert binding.implementation.startswith(
        "tributes.microstructure.order_flow_imbalance."
    )
    assert S.CHANNEL_TRADES in binding.signal_channels


def test_a_changed_universe_is_refused_rather_than_absorbed(t0002_frontmatter):
    """A universe change is a pre-registration change; it must be deliberate."""
    frontmatter = dict(t0002_frontmatter)
    frontmatter["universe"] = "kraken_spot_btc_only"
    with pytest.raises(NoBindingError) as exc:
        binding_for(frontmatter)
    assert "pre-registration change" in str(exc.value)


# ---------------------------------------------------------------------------
# The grid is the pre-registered surface
# ---------------------------------------------------------------------------


def test_the_grid_is_the_spec_step6_sensitivity_surface(t0002_frontmatter):
    """±50% on every parameter, at the smallest odd step count (SPEC §8 step 6).

    Nine cells is nine trials, permanently. The grid must therefore be exactly
    the pre-registered test and nothing more.
    """
    binding = binding_for(t0002_frontmatter)
    cells = binding.cells()
    assert len(cells) == 9
    windows = sorted({cell["window"] for cell in cells})
    thresholds = sorted({cell["threshold"] for cell in cells})
    assert windows == [10, 20, 30]  # 20 ± 50%, coerced to whole bars
    assert thresholds == [0.3, 0.6, 0.9]
    assert SPAN == 0.5
    # The registered point is itself a cell — otherwise the surface would not
    # contain the configuration the manifest actually declares.
    assert {"window": 20, "threshold": 0.6} in cells


def test_every_swept_window_is_a_whole_number_of_bars(t0002_frontmatter):
    """The strategy's ``deque(maxlen=...)`` cannot take a float, and the trial
    tags must record the parameters that actually ran."""
    for cell in binding_for(t0002_frontmatter).cells():
        assert isinstance(cell["window"], int)


def test_the_grid_is_immutable_once_declared(t0002_frontmatter):
    grid = binding_for(t0002_frontmatter).grid()
    assert len(grid) == 9
    assert not hasattr(grid, "add")
    first = grid[0]
    first["window"] = 999
    assert grid[0]["window"] != 999


# ---------------------------------------------------------------------------
# What is deliberately not bound
# ---------------------------------------------------------------------------


def test_only_t0002_t0007_and_t0008_are_bound_and_the_rest_say_why():
    """Derived from the manifests on disk, not from a list typed here.

    A hard-coded set let T-0006 land with no entry either way — neither bound
    nor explained — which is exactly the silence this module's docstring says
    it exists to prevent ("we have not wired it" and "it cannot be run" are
    different facts). Deriving it means the next manifest either gets a
    binding or gets a reason, and cannot get neither.

    T-0007 moved from UNBOUND to BINDINGS once the universe could be resolved
    at run time (D-160 named that as the one thing in the way); T-0008
    likewise, once RULES Amendment 7 (D-179) licensed a fill from the
    backfilled candle history (D-183). A tribute is in exactly one of the two
    tables, never both.
    """
    from tools.lint_manifests import parse_frontmatter

    repo_root = Path(__file__).resolve().parents[2]
    manifest_ids = {
        str(parse_frontmatter(p.read_text(encoding="utf-8"))["id"])
        for p in sorted((repo_root / "tributes").rglob("*.md"))
    }
    assert sorted(BINDINGS) == ["T-0002", "T-0007", "T-0008"]
    assert not set(BINDINGS) & set(UNBOUND)
    accounted = set(BINDINGS) | set(UNBOUND)
    assert manifest_ids <= accounted, (
        f"manifest(s) {sorted(manifest_ids - accounted)} are neither bound nor listed "
        "in UNBOUND with a reason"
    )
    for tribute_id, reason in UNBOUND.items():
        with pytest.raises(NoBindingError) as exc:
            binding_for({"id": tribute_id})
        assert reason.split(".")[0] in str(exc.value)


def test_an_unknown_tribute_gets_a_generic_but_specific_refusal():
    with pytest.raises(NoBindingError) as exc:
        binding_for({"id": "T-4242"})
    assert "funnel/bindings.py" in str(exc.value)


# ---------------------------------------------------------------------------
# Applying a per-asset rule across a declared universe
# ---------------------------------------------------------------------------


class _Recorder:
    def __init__(self, symbol):
        self.symbol = symbol
        self.seen = []

    def __call__(self, ctx):
        self.seen.append(ctx.event.symbol)
        return None


def test_per_symbol_gives_each_symbol_its_own_instance_and_no_one_elses_events():
    """The universe fan-out must not let one asset's state see another's flow."""
    made = {}

    def factory(symbol):
        made[symbol] = _Recorder(symbol)
        return made[symbol]

    strategy = per_symbol(factory, ["BTC-USD", "ETH-USD"])
    for symbol in ("BTC-USD", "ETH-USD", "BTC-USD", "DOGE-USD"):
        strategy(_ctx(symbol))

    assert made["BTC-USD"].seen == ["BTC-USD", "BTC-USD"]
    assert made["ETH-USD"].seen == ["ETH-USD"]
    assert set(made) == {"BTC-USD", "ETH-USD"}  # no instance for an undeclared symbol


def _ctx(symbol):
    from types import SimpleNamespace

    return SimpleNamespace(event=SimpleNamespace(symbol=symbol))


# ---------------------------------------------------------------------------
# T-0007: a universe resolved at run time, never frozen into the binding
# ---------------------------------------------------------------------------

T0007_MANIFEST = (
    Path(__file__).resolve().parents[2] / "tributes" / "reversal" / "T-0007-short-term-reversal.md"
)


@pytest.fixture
def t0007_frontmatter():
    return linter.parse_frontmatter(T0007_MANIFEST.read_text(encoding="utf-8"))


def _fake_universe_table(tmp_path):
    """A three-name membership table in the loader's own on-disk format.

    Written through ``universe_loader.write_table`` so the round trip under
    test is the shipped one; ``tmp_path`` is outside the checkout, which the
    licence guard permits (the operator's own disk, their call).
    """
    from cornucopia.loaders import Listing
    from districts.d2.universe_loader import write_table

    ts = lambda s: pd.Timestamp(s, tz="UTC")  # noqa: E731
    listings = [
        Listing(venue="ALPACA", symbol="ZZZZ", listed_ts=ts("1990-01-01"), delisted_ts=None),
        Listing(venue="ALPACA", symbol="AAPL", listed_ts=ts("1980-12-12"), delisted_ts=None),
        Listing(venue="ALPACA", symbol="LEH", listed_ts=ts("1994-05-31"), delisted_ts=ts("2008-09-18")),
    ]
    path, _ = write_table(listings, tmp_path / "d2" / "universe.csv.gz")
    return path


def test_t0007_registered_parameters_still_appear_in_the_manifest(t0007_frontmatter):
    """The same drift alarm T-0002 has: every number is a quotation."""
    binding = binding_for(t0007_frontmatter)
    entry, exit_ = t0007_frontmatter["entry_rules"], t0007_frontmatter["exit_rules"]
    assert "lookback (5)" in entry
    assert "move_threshold (0.05)" in entry
    assert "volume_ratio_max (1.0)" in entry
    # The two fixed quantities are stated as fixed, in the same prose.
    assert "the 60 sessions before it form the volume" in entry
    assert "a fixed denominator, not a swept parameter" in entry
    assert "hold = lookback" in exit_
    assert binding.registered_params == {
        "lookback": 5.0,
        "move_threshold": 0.05,
        "volume_ratio_max": 1.0,
    }
    assert binding.universe_key == t0007_frontmatter["universe"] == "crsp_common_shares"
    assert "tributes/reversal/short_term_reversal.py" in entry
    assert binding.implementation.startswith("tributes.reversal.short_term_reversal.")
    assert binding.signal_channels == (CHANNEL_D2_BARS,)
    assert binding.pricing_channels == ()


def test_t0007_binds_the_d2_registry_and_its_own_store_not_the_recorders():
    """D-160: daily bars live outside the recorder's registry on purpose."""
    from districts.d2.schemas import SCHEMAS as D2_SCHEMAS

    binding = BINDINGS["T-0007"]
    assert binding.schemas is D2_SCHEMAS
    assert CHANNEL_D2_BARS not in S.SCHEMAS
    assert binding.store_factory is not None
    assert BINDINGS["T-0002"].schemas is None and BINDINGS["T-0002"].store_factory is None


def test_t0007_cells_are_the_full_step6_surface_with_distinct_integer_axes():
    """Three registered axes at three steps: 27 cells, every one a trial.

    The integer axes must not collapse — lookback 5 ± 50% is 2.5/7.5, and
    rounding has to leave three distinct whole numbers of sessions or the
    module raises rather than shrink the pre-registered surface.
    """
    binding = BINDINGS["T-0007"]
    cells = binding.cells()
    assert len(cells) == 3 ** 3 == 27
    assert sorted({c["lookback"] for c in cells}) == [2, 5, 8]
    assert not any("hold" in c or "baseline_window" in c for c in cells), (
        "the hold is the formation horizon and the baseline is fixed: neither is an axis"
    )
    assert sorted({c["move_threshold"] for c in cells}) == [0.025, 0.05, 0.075]
    assert sorted({c["volume_ratio_max"] for c in cells}) == [0.5, 1.0, 1.5]
    for cell in cells:
        for name in binding.integer_params:
            assert isinstance(cell[name], int)
    assert {"lookback": 5, "move_threshold": 0.05, "volume_ratio_max": 1.0} in cells
    assert len(binding.grid()) == 27


def test_t0007_factory_builds_the_registered_strategy_per_symbol():
    from tributes.reversal.short_term_reversal import ShortTermReversalStrategy

    binding = BINDINGS["T-0007"]
    cell = {"lookback": 2, "move_threshold": 0.075, "volume_ratio_max": 0.5}
    strategy = binding.strategy_factory(cell, ["AAPL", "MSFT"])
    instances = strategy.__closure__[0].cell_contents  # per_symbol's instance map
    assert set(instances) == {"AAPL", "MSFT"}
    for inst in instances.values():
        assert isinstance(inst, ShortTermReversalStrategy)
        # the baseline is the fixed 60; the hold equals the formation horizon
        assert (inst.lookback, inst.baseline_window, inst.hold) == (2, 60, 2)
        assert (inst.move_threshold, inst.volume_ratio_max) == (0.075, 0.5)


def test_importing_the_bindings_reads_no_universe_table():
    """``BINDINGS`` must import on a machine that has never held a CRSP row."""
    import dataclasses

    binding = BINDINGS["T-0007"]
    assert binding.resolves_at_runtime
    assert binding.declared_symbols == ()
    # Nothing has been resolved merely by constructing and inspecting it.
    assert "symbols" not in binding.__dict__
    assert "resolved at run time" in binding._universe_words()
    assert dataclasses.is_dataclass(binding)


def test_t0007_symbols_resolve_from_the_point_in_time_table_as_of_the_data_end(tmp_path):
    import dataclasses

    from funnel.bindings import d2_universe_symbols

    table = _fake_universe_table(tmp_path)
    resolver = lambda asof: d2_universe_symbols(asof, path=table)  # noqa: E731
    binding = dataclasses.replace(BINDINGS["T-0007"], symbol_resolver=resolver)

    during = binding.at(pd.Timestamp("2008-06-30", tz="UTC"))
    assert during.symbols == ("AAPL", "LEH", "ZZZZ")
    after = binding.at(pd.Timestamp("2010-01-04", tz="UTC"))
    assert after.symbols == ("AAPL", "ZZZZ"), "a name delisted before the data end has no bars"
    # at() returns a new instance; the original is untouched and uncached.
    assert binding.universe_asof is None and "symbols" not in binding.__dict__
    assert during.symbols is during.symbols, "resolved once per instance"
    assert "3 names, point-in-time as of 2008-06-30" in during.describe_universe()


def test_the_default_asof_is_the_bar_loaders_research_end(tmp_path):
    """No --data-end named: the names are the ones the default pull holds."""
    from districts.d2.bars_loader import RESEARCH_END, select_symbols
    from districts.d2.universe_loader import read_table
    from funnel.bindings import d2_universe_symbols

    table = _fake_universe_table(tmp_path)
    assert d2_universe_symbols(None, path=table) == tuple(
        select_symbols(read_table(table), RESEARCH_END, max_symbols=None)
    )
    assert d2_universe_symbols(None, path=table) == ("AAPL", "ZZZZ")


def test_resolution_without_the_table_refuses_with_the_loaders_own_message(tmp_path):
    import dataclasses

    from funnel.bindings import d2_universe_symbols

    missing = tmp_path / "absent" / "universe.csv.gz"
    binding = dataclasses.replace(
        BINDINGS["T-0007"], symbol_resolver=lambda asof: d2_universe_symbols(asof, path=missing)
    )
    with pytest.raises(FileNotFoundError, match="districts.d2.universe_loader"):
        binding.symbols
    with pytest.raises(FileNotFoundError, match="districts.d2.universe_loader"):
        binding.at(pd.Timestamp("2020-01-01", tz="UTC")).symbols


def test_a_universe_that_resolves_to_nothing_is_refused(tmp_path):
    import dataclasses

    from funnel.bindings import d2_universe_symbols

    table = _fake_universe_table(tmp_path)
    binding = dataclasses.replace(
        BINDINGS["T-0007"], symbol_resolver=lambda asof: d2_universe_symbols(asof, path=table)
    )
    with pytest.raises(ValueError, match="no names"):
        binding.at(pd.Timestamp("1970-01-01", tz="UTC")).symbols


def test_a_long_universe_is_previewed_not_dumped():
    import dataclasses

    names = tuple(f"S{i:04d}" for i in range(500))
    binding = dataclasses.replace(BINDINGS["T-0007"], symbol_resolver=lambda asof: names)
    line = binding.describe_universe()
    assert line.startswith("500 names, point-in-time as of the loader default")
    assert "S0000, S0001" in line and "+494 more" in line
    assert "S0499" not in line
    assert BINDINGS["T-0002"].describe_universe() == "BTC-USD, ETH-USD, SOL-USD"


def test_a_binding_declares_or_resolves_its_universe_never_both_or_neither():
    import dataclasses

    with pytest.raises(ValueError, match="never both"):
        dataclasses.replace(BINDINGS["T-0002"], symbol_resolver=lambda asof: ("X",))
    with pytest.raises(ValueError, match="never both"):
        dataclasses.replace(BINDINGS["T-0002"], declared_symbols=())


def test_a_changed_t0007_universe_is_refused_without_reading_any_table(t0007_frontmatter):
    """The mismatch message must not itself try to resolve the universe."""
    frontmatter = dict(t0007_frontmatter)
    frontmatter["universe"] = "sp500_current_members"
    with pytest.raises(NoBindingError) as exc:
        binding_for(frontmatter)
    assert "pre-registration change" in str(exc.value)
    assert "resolved at run time" in str(exc.value)
