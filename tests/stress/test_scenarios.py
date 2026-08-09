"""The scenario library: every registered scenario is valid, stated, and documented.

A stress scenario is a pre-registration artifact, so the failure this file
guards against is *drift* — a parameter edited in the code while
``stress/SCENARIOS.md`` keeps describing the old one, or a new scenario added
with no written justification at all. A CVaR is only as defensible as the
paths under it, and the paths are only as defensible as the document nobody
updated.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from stress.moments import theoretical_funding_mean, theoretical_moments
from stress.params import StressSpec
from stress.scenarios import (
    ASSET_NAMES,
    CALM,
    CALM_FUNDING_RATE,
    CRASH,
    FUNDING_STRESS,
    PLAIN_DIFFUSION,
    SCENARIOS,
    STRESSED_FUNDING_RATE,
    VOL_REGIME,
    get_scenario,
    list_scenarios,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DOC = REPO_ROOT / "stress" / "SCENARIOS.md"


def test_the_registry_is_keyed_by_each_scenarios_own_name():
    for key, spec in SCENARIOS.items():
        assert key == spec.name
    assert set(list_scenarios()) == set(SCENARIOS)


def test_get_scenario_names_the_alternatives_on_a_typo():
    assert get_scenario("crash") is CRASH
    with pytest.raises(KeyError, match="no stress scenario 'crashh'"):
        get_scenario("crashh")


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_every_scenario_is_a_valid_spec_that_can_describe_itself(name):
    spec = SCENARIOS[name]
    assert isinstance(spec, StressSpec)
    described = spec.describe()
    assert spec.name in described
    assert "stationary_share" in described
    assert len(spec.description) > 80, "a one-line description is not a justification"


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_every_scenario_is_documented_in_scenarios_md(name):
    """The tripwire that keeps the document honest.

    ``stress/SCENARIOS.md`` is where the parameters are argued for. A scenario
    that exists in code and not in the document is an unjustified assumption
    with a name.
    """
    text = SCENARIO_DOC.read_text(encoding="utf-8")
    assert "`{}`".format(name) in text, (
        "scenario {!r} is registered but not described in stress/SCENARIOS.md".format(name)
    )


def test_the_documentation_states_what_these_paths_are_not():
    # Whitespace-normalized: the document is hard-wrapped, so a claim can span
    # a line break and still be the same sentence.
    text = " ".join(SCENARIO_DOC.read_text(encoding="utf-8").split())
    for claim in (
        "They are not estimates",
        "Nothing here is fitted to recorded data",
        "That path is gated and is not this package",  # Kronos, D-028(c)
    ):
        assert claim in text, "SCENARIOS.md no longer states: {}".format(claim)


def test_the_stress_universe_matches_the_recorded_universe():
    """The scenarios and the live book must be talking about the same assets.

    Subset, not equality: adding a symbol to the recording universe is a normal
    change and should not fail here. *Dropping* one that a scenario prices is
    the divergence worth catching — the scenario would then be stressing an
    asset nobody records.
    """
    config = REPO_ROOT / "config" / "d1_universe.yaml"
    if not config.exists():  # pragma: no cover - the file is committed
        pytest.skip("config/d1_universe.yaml is absent")
    recorded = set(yaml.safe_load(config.read_text(encoding="utf-8"))["venues"]["kraken"]["symbols"])
    missing = set(ASSET_NAMES) - recorded
    assert not missing, (
        "stress scenarios price {} which config/d1_universe.yaml no longer "
        "records; update stress/scenarios.py deliberately".format(sorted(missing))
    )


# --- each scenario is the thing it claims to be -----------------------------
def test_plain_diffusion_has_no_structure_at_all():
    assert PLAIN_DIFFUSION.systemic_jumps.is_off
    assert all(a.idiosyncratic_jumps.is_off for a in PLAIN_DIFFUSION.assets)
    assert all(a.funding is None for a in PLAIN_DIFFUSION.assets)
    assert PLAIN_DIFFUSION.regime_switching.n_regimes == 1
    assert not PLAIN_DIFFUSION.has_funding


def test_calm_is_the_only_scenario_with_a_positive_drift():
    positive = {
        spec.name
        for spec in SCENARIOS.values()
        if any(a.drift_per_year > 0 for a in spec.assets)
    }
    assert positive == {"calm"}


def test_vol_regime_isolates_switching_by_having_no_jumps():
    assert VOL_REGIME.systemic_jumps.is_off
    assert all(a.idiosyncratic_jumps.is_off for a in VOL_REGIME.assets)
    assert VOL_REGIME.regime_switching.n_regimes == 2
    stress = VOL_REGIME.regime_switching.regimes[1]
    assert stress.vol_multiplier == 3.0
    assert stress.correlation_override is not None


def test_crash_turns_everything_on_at_once():
    assert not CRASH.systemic_jumps.is_off
    assert CRASH.systemic_jumps.mean_log_size < -0.10
    assert all(not a.idiosyncratic_jumps.is_off for a in CRASH.assets)
    stress = CRASH.regime_switching.regimes[1]
    assert stress.vol_multiplier > 1.0
    assert stress.jump_intensity_multiplier > 1.0
    assert stress.correlation_override is not None


def test_crash_correlations_rise_but_never_reach_one():
    """A singular correlation matrix has no Cholesky factor, and claiming
    perfect co-movement is a stronger statement than a crash supports."""
    for spec in SCENARIOS.values():
        for regime in spec.regime_switching.regimes:
            override = regime.correlation_override
            if override is None:
                continue
            offdiagonal = override[~np.eye(spec.n_assets, dtype=bool)]
            assert offdiagonal.max() < 1.0
            assert offdiagonal.min() > 0.5


def test_systemic_betas_are_ordered_btc_eth_sol():
    betas = [a.systemic_beta for a in CRASH.assets]
    assert betas == sorted(betas)
    assert betas[0] == 1.0


def test_funding_stress_inverts_funding_and_calm_does_not():
    assert CALM_FUNDING_RATE > 0
    assert STRESSED_FUNDING_RATE < 0
    inversion = FUNDING_STRESS.assets[0].funding.regime_overrides
    assert inversion == {"inversion": STRESSED_FUNDING_RATE}
    assert theoretical_funding_mean(FUNDING_STRESS, "BTC-USD") < 0
    assert theoretical_funding_mean(CALM, "BTC-USD") == pytest.approx(CALM_FUNDING_RATE)


def test_funding_stress_couples_funding_to_the_price_shock():
    """The mechanism: the rate collapses while the price does. A zero
    correlation would make it an unrelated nuisance rather than a stress."""
    assert FUNDING_STRESS.assets[0].funding.shock_correlation == 0.70
    assert CALM.assets[0].funding.shock_correlation == 0.0


def test_the_scenarios_are_ordered_by_tail_severity():
    """calm ≺ vol_regime ≺ crash in excess kurtosis, from the closed form
    alone — before a single path is generated."""
    kurtoses = [
        theoretical_moments(spec, "BTC-USD").excess_kurtosis
        for spec in (CALM, FUNDING_STRESS, VOL_REGIME, CRASH)
    ]
    assert kurtoses == sorted(kurtoses), kurtoses


def test_no_scenario_compensates_its_jumps():
    """Jumps are supposed to hurt. ``compensate_jumps`` exists to isolate tail
    shape from mean shift in analysis; a stress scenario that used it would be
    quietly giving back the drag its own jumps create."""
    assert not any(spec.compensate_jumps for spec in SCENARIOS.values())


def test_every_scenario_uses_daily_steps():
    # Not a law of nature — but a mixed set would make the horizons in
    # SCENARIOS.md mean different things per scenario, silently.
    assert {spec.steps_per_year for spec in SCENARIOS.values()} == {365.0}
