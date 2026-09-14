"""The binding is wiring, not authorship — these tests are what makes that true.

``funnel.bindings`` is the only place a tribute id becomes Python, and the two
things it carries that could drift from the pre-registration are the
registered parameter point and the declared universe. Both are checked against
the manifest file on disk, so an edit to either document fails here rather
than quietly changing what the gauntlet runs.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from cornucopia.recorder import schemas as S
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


def test_only_t0002_is_bound_and_the_rest_say_why():
    """Derived from the manifests on disk, not from a list typed here.

    A hard-coded set let T-0006 land with no entry either way — neither bound
    nor explained — which is exactly the silence this module's docstring says
    it exists to prevent ("we have not wired it" and "it cannot be run" are
    different facts). Deriving it means the next manifest either gets a
    binding or gets a reason, and cannot get neither.
    """
    from tools.lint_manifests import parse_frontmatter

    repo_root = Path(__file__).resolve().parents[2]
    manifest_ids = {
        str(parse_frontmatter(p.read_text(encoding="utf-8"))["id"])
        for p in sorted((repo_root / "tributes").rglob("*.md"))
    }
    assert sorted(BINDINGS) == ["T-0002"]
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
