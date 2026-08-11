"""mentors.sampler — drawing structured candidates from the SPEC §10 grammar.

Every claim the sampler makes gets the test that would FAIL if it were
false, not a test that merely exercises the code path:

* determinism — two independently constructed samplers with the same seed
  and space produce byte-identical sequences, and a *pinned literal* catches
  a silent change to the draw sequence that mutual agreement would not;
* no replacement — hundreds of draws across many batches, zero repeats, in
  both modes;
* deduplication — a blocked cell provably vanishes from an otherwise
  identical run;
* validator-acceptance — every emitted candidate goes through
  ``validate_hypothesis``, and one emitted candidate goes all the way
  through ``draft_tribute`` to a linted manifest on disk, because a sampler
  whose output is never checked against the validator is a generator of
  rejects.
"""
from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

REPO_ROOT = Path(__file__).resolve().parents[2]

from mentors.draft import draft_tribute  # noqa: E402
from mentors.errors import GrammarRejected  # noqa: E402
from mentors.grammar import Hypothesis, validate_hypothesis  # noqa: E402
from mentors.llm import FakeLlmClient  # noqa: E402
from mentors.ratelimit import RateLimiter  # noqa: E402
from mentors.sampler import (  # noqa: E402
    AXIS_ORDER,
    EXHAUSTIVE_MAX_CELLS,
    MANIFEST_AXES,
    AxisSpace,
    GrammarCell,
    GrammarSampler,
    SeenTributes,
    default_candidate_name,
    projected_key,
    scaffold_dresser,
    seen_from_hypotheses,
    seen_from_manifests,
    structural_key,
)

from tests.mentors.fixtures import (  # noqa: E402
    FIXED_CREATED,
    FIXED_NOW,
    VALID_MECHANISM_RESPONSE,
    hypothesis,
)

KILL_CRITERIA = ({"dsr_below": 0.0}, {"pbo_above": 0.5})


def dresser():
    return scaffold_dresser(predicted_sign="positive", kill_criteria=KILL_CRITERIA)


def small_space() -> AxisSpace:
    """24 cells — comfortably under the exhaustive threshold."""
    return AxisSpace(
        signal_families=("carry", "momentum"),
        universes=("top20_perps", "us_equities_liquid"),
        horizons=("8h", "1d", "1w"),
        conditioning_variables=("unconditional", "realized_vol_percentile"),
        sizing_schemes=("equal_weight",),
    )


def sampler(space=None, *, seed=0, seen=SeenTributes(), exhaustive_max=EXHAUSTIVE_MAX_CELLS):
    return GrammarSampler(
        space=space if space is not None else AxisSpace(),
        dress=dresser(),
        seed=seed,
        seen=seen,
        exhaustive_max=exhaustive_max,
    )


def drain(source: GrammarSampler, total: int, batch: int = 7):
    """Pull ``total`` candidates in ``batch``-sized calls, as the flow does."""
    drawn = []
    while len(drawn) < total:
        got = source.next_batch(min(batch, total - len(drawn)))
        if not got:
            break
        drawn.extend(got)
    return drawn


# --- the product space -------------------------------------------------------


def test_space_size_is_the_product_of_its_axes():
    space = small_space()
    assert space.size == 2 * 2 * 3 * 2 * 1 == 24


def test_cell_index_is_a_bijection_over_the_whole_space():
    space = small_space()
    cells = [space.cell_at(i) for i in range(space.size)]
    assert len(set(cells)) == space.size
    assert [space.index_of(cell) for cell in cells] == list(range(space.size))


def test_enumeration_order_is_lexicographic_in_the_canonical_axis_order():
    space = small_space()
    keys = [cell.key for cell in space]
    assert keys == sorted(keys), "enumeration must be a defined, stable order"
    assert AXIS_ORDER == (
        "signal_family",
        "universe",
        "horizon",
        "conditioning_variable",
        "sizing_scheme",
    )


def test_axis_argument_order_cannot_change_the_space_or_its_fingerprint():
    """Same SET of values, typed in a different order (and with a duplicate)
    — same space, same fingerprint, same enumeration. Otherwise 'same
    grammar' would depend on how a caller happened to type it."""
    a = AxisSpace(horizons=("8h", "1d", "1w"), signal_families=("carry", "momentum"))
    b = AxisSpace(signal_families=("momentum", "carry", "carry"), horizons=("1w", "8h", "1d"))
    assert a == b
    assert a.fingerprint() == b.fingerprint()
    assert [c.key for c in a] == [c.key for c in b]


def test_space_fingerprint_is_identical_in_a_separate_process():
    """A salted builtin ``hash()`` would make the recorded fingerprint
    meaningless the moment the process restarts. This is the test that
    catches that, and it must run out-of-process to do so."""
    here = AxisSpace().fingerprint()
    proc = subprocess.run(
        [sys.executable, "-c", "from mentors.sampler import AxisSpace; print(AxisSpace().fingerprint())"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == here


@pytest.mark.parametrize(
    "kwargs",
    [
        {"signal_families": ("not_a_family",)},
        {"universes": ("not_a_universe",)},
        {"horizons": ("eight_hours",)},
        {"horizons": ("0h",)},
        {"conditioning_variables": ("   ",)},
        {"sizing_schemes": ("yolo_max_leverage",)},
    ],
)
def test_space_refuses_any_axis_value_the_validator_would_reject(kwargs):
    with pytest.raises(GrammarRejected):
        AxisSpace(**kwargs)


def test_space_refuses_an_empty_axis():
    with pytest.raises(ValueError):
        AxisSpace(horizons=())


# --- the crossover rule ------------------------------------------------------


def test_small_space_enumerates_and_large_space_samples():
    assert sampler(small_space()).mode == "exhaustive"
    assert sampler(AxisSpace()).mode == "sampled"
    assert AxisSpace().size > EXHAUSTIVE_MAX_CELLS


def test_crossover_threshold_is_the_only_thing_that_decides_the_mode():
    space = small_space()
    assert sampler(space, exhaustive_max=space.size).mode == "exhaustive"
    assert sampler(space, exhaustive_max=space.size - 1).mode == "sampled"


# --- determinism -------------------------------------------------------------


def test_same_seed_and_space_give_the_identical_sequence():
    first = [h.name for h in drain(sampler(seed=20260810), 40)]
    second = [h.name for h in drain(sampler(seed=20260810), 40)]
    assert first == second
    assert len(first) == 40


def test_a_different_seed_gives_a_different_sequence():
    first = [h.name for h in drain(sampler(seed=1), 40)]
    second = [h.name for h in drain(sampler(seed=2), 40)]
    assert first != second


def test_the_sampled_sequence_is_pinned_to_a_literal():
    """Mutual agreement between two samplers only proves they agree with each
    other. This pins the actual sequence, so a change in the RNG, the axis
    order, the default vocabularies, or the index decoding shows up as a
    failing test rather than as a quietly different set of ideas tried.

    If this fails and the change was intended, re-pin it AND record what
    changed — a sampler whose recorded seed no longer replays its own
    history has lost the property the record exists for.
    """
    drawn = [h.name for h in sampler(seed=20260810).next_batch(3)]
    assert drawn == [
        "event_realized_vol_percentile_us_equities_liquid_1d_fixed_fractional_kelly",
        "carry_realized_vol_percentile_sp500_constituents_3d_fixed_fractional_kelly",
        "vol_liquidation_intensity_top20_perps_3d_vol_target_5pct",
    ]


def test_exhaustive_mode_does_not_consume_the_seed():
    """In the enumerate branch the whole space is covered anyway, so coverage
    must not depend on luck — the seed is documented as irrelevant there and
    this proves it is."""
    space = small_space()
    a = [h.name for h in drain(sampler(space, seed=1), 100)]
    b = [h.name for h in drain(sampler(space, seed=99999), 100)]
    assert a == b == [default_candidate_name(cell) for cell in space]


def test_record_replays_the_draw_from_plain_data():
    source = sampler(seed=4242)
    drawn = drain(source, 12)
    record = source.record()

    assert record.seed == 4242
    assert record.mode == "sampled"
    assert record.space_fingerprint == AxisSpace().fingerprint()
    assert record.emitted == tuple(structural_key(h) for h in drawn)
    assert record.as_dict()["emitted"] == [list(structural_key(h)) for h in drawn]

    replayed = drain(sampler(seed=record.seed), 12)
    assert [structural_key(h) for h in replayed] == list(record.emitted)


# --- no replacement ----------------------------------------------------------


def test_sampled_mode_never_repeats_a_candidate_across_many_batches():
    """Drawing the same cell twice and calling it two ideas is the subtle way
    to inflate apparent breadth — RULES §2 counts every trial and never
    decrements."""
    drawn = drain(sampler(seed=11), 300, batch=7)
    keys = [structural_key(h) for h in drawn]
    assert len(keys) == 300
    assert len(set(keys)) == 300


def test_exhaustive_mode_covers_the_space_exactly_once():
    space = small_space()
    drawn = drain(sampler(space, seed=0), space.size + 50, batch=5)
    keys = [structural_key(h) for h in drawn]
    assert sorted(keys) == sorted(cell.key for cell in space)
    assert len(keys) == len(set(keys)) == space.size


def test_batch_boundaries_neither_repeat_nor_skip():
    space = small_space()
    split = sampler(space, seed=0)
    chunked = [h.name for h in split.next_batch(5)] + [h.name for h in split.next_batch(19)]
    whole = [h.name for h in sampler(space, seed=0).next_batch(24)]
    assert chunked == whole


def test_an_exhausted_sampler_returns_nothing_rather_than_padding():
    space = small_space()
    source = sampler(space, seed=0)
    assert len(source.next_batch(space.size)) == space.size
    assert source.exhausted
    assert source.next_batch(5) == ()


@pytest.mark.parametrize("limit", [0, -1, -100])
def test_a_non_positive_limit_draws_nothing(limit):
    assert sampler(small_space()).next_batch(limit) == ()


# --- deduplication -----------------------------------------------------------


def test_an_exact_seen_key_is_not_re_emitted():
    space = small_space()
    baseline = [structural_key(h) for h in drain(sampler(space, seed=0), 100)]
    blocked = baseline[3]

    seen = SeenTributes(keys=frozenset({blocked}))
    filtered = [structural_key(h) for h in drain(sampler(space, seed=0, seen=seen), 100)]

    assert blocked in baseline
    assert blocked not in filtered
    assert filtered == [key for key in baseline if key != blocked]


def test_a_manifest_projection_blocks_the_whole_conditioning_row():
    """The SPEC §7 manifest does not record the conditioning variable, so a
    manifest can only be matched on four axes — and matching on four blocks
    every conditioning variable over them, deliberately."""
    space = small_space()
    row = ("carry", "top20_perps", "8h", "equal_weight")
    seen = SeenTributes(projections=frozenset({row}))

    drawn = [h for h in drain(sampler(space, seed=0, seen=seen), 100)]

    assert drawn, "blocking one row must not block the whole space"
    assert all(projected_key(h) != row for h in drawn)
    assert len(drawn) == space.size - len(space.conditioning_variables)


def test_seen_from_hypotheses_blocks_an_already_drafted_structure():
    existing = hypothesis()
    space = AxisSpace(
        signal_families=(existing.signal_family,),
        universes=(existing.universe,),
        horizons=(existing.horizon,),
        conditioning_variables=(existing.conditioning_variable, "realized_vol_percentile"),
        sizing_schemes=(existing.sizing_scheme,),
    )
    seen = seen_from_hypotheses([existing])

    assert sampler(space, seen=seen).next_batch(10) == ()
    assert len(sampler(space).next_batch(10)) == 2


def _write_manifest(path: Path, **fields) -> Path:
    body = "\n".join(f"{key}: {value}" for key, value in fields.items())
    path.write_text(f"---\n{body}\n---\n\nnotes\n", encoding="utf-8")
    return path


def test_seen_from_manifests_reads_the_four_recoverable_axes(tmp_path):
    _write_manifest(
        tmp_path / "T-0900.md",
        id="T-0900",
        family="carry",
        universe="top20_perps",
        horizon="8h",
        sizing="equal_weight",
    )
    seen = seen_from_manifests([tmp_path])

    assert seen.projections == frozenset({("carry", "top20_perps", "8h", "equal_weight")})
    assert seen.keys == frozenset()
    assert seen.unreadable == ()
    assert seen.blocks(
        GrammarCell("carry", "top20_perps", "8h", "unconditional", "equal_weight")
    )


def test_seen_from_manifests_recovers_an_exact_key_when_the_axis_is_recorded(tmp_path):
    _write_manifest(
        tmp_path / "T-0901.md",
        family="carry",
        universe="top20_perps",
        horizon="8h",
        sizing="equal_weight",
        conditioning_variable="realized_vol_percentile",
    )
    seen = seen_from_manifests([tmp_path])

    assert ("carry", "top20_perps", "8h", "realized_vol_percentile", "equal_weight") in seen.keys


def test_seen_from_manifests_reports_what_it_could_not_read(tmp_path):
    """A file that cannot be read must be reported, never silently skipped:
    'we deduplicated against nothing' is exactly the failure that re-proposes
    an idea already in flight."""
    (tmp_path / "not_a_manifest.md").write_text("no frontmatter here\n", encoding="utf-8")
    _write_manifest(tmp_path / "missing_axes.md", id="T-0902", family="carry")

    seen = seen_from_manifests([tmp_path])

    assert seen.projections == frozenset()
    reasons = {Path(path).name: reason for path, reason in seen.unreadable}
    assert set(reasons) == {"not_a_manifest.md", "missing_axes.md"}
    assert "frontmatter" in reasons["not_a_manifest.md"]
    assert "missing" in reasons["missing_axes.md"]


def test_seen_from_manifests_reports_a_path_that_is_not_there(tmp_path):
    """A mistyped drafts directory is the cheapest way to end up
    deduplicating against nothing while believing you deduplicated."""
    seen = seen_from_manifests([tmp_path / "drafts_that_do_not_exist"])
    assert seen.projections == frozenset()
    assert [reason for _, reason in seen.unreadable] == ["path does not exist"]


def test_seen_from_manifests_reads_the_committed_tributes_directory():
    """The seam works against the real repo, and the manifest axes it finds
    are reported rather than assumed."""
    seen = seen_from_manifests([REPO_ROOT / "tributes"])
    assert seen.projections, "the committed manifests must yield at least one projection"
    assert all(len(key) == len(MANIFEST_AXES) for key in seen.projections)


def test_a_fully_blocked_space_yields_nothing_rather_than_a_duplicate():
    space = small_space()
    seen = SeenTributes(keys=frozenset(cell.key for cell in space))
    assert sampler(space, seen=seen).next_batch(10) == ()


def test_combining_seen_sets_keeps_both_levels():
    a = SeenTributes(keys=frozenset({("a",)}), projections=frozenset({("p",)}))
    b = SeenTributes(keys=frozenset({("b",)}), unreadable=(("x.md", "why"),))
    combined = a.combined_with(b)
    assert combined.keys == frozenset({("a",), ("b",)})
    assert combined.projections == frozenset({("p",)})
    assert combined.unreadable == (("x.md", "why"),)


def test_seen_fingerprint_changes_with_content_and_not_with_iteration_order():
    a = SeenTributes(keys=frozenset({("x", "y"), ("p", "q")}))
    b = SeenTributes(keys=frozenset({("p", "q"), ("x", "y")}))
    c = SeenTributes(keys=frozenset({("x", "y")}))
    assert a.fingerprint() == b.fingerprint()
    assert a.fingerprint() != c.fingerprint()


def test_structural_key_ignores_predicted_sign():
    """Both signs of one structure are one idea, not two — if sign were part
    of the key the sampler could spend two trials guaranteeing that one of
    them 'works'."""
    positive = hypothesis(predicted_sign="positive")
    negative = hypothesis(predicted_sign="negative")
    assert structural_key(positive) == structural_key(negative)
    assert "predicted_sign" not in AXIS_ORDER


# --- validator acceptance ----------------------------------------------------


def test_every_candidate_in_a_fully_enumerated_space_passes_the_validator():
    space = small_space()
    for candidate in drain(sampler(space, seed=0), space.size):
        assert validate_hypothesis(candidate) == [], candidate


def test_every_candidate_sampled_from_the_default_space_passes_the_validator():
    for candidate in drain(sampler(seed=5), 200):
        assert isinstance(candidate, Hypothesis)
        assert validate_hypothesis(candidate) == [], candidate


def test_a_dresser_that_produces_an_invalid_candidate_raises_here():
    """The failing-if-wrong test for validator-acceptance: swap in a dresser
    that returns a bad predicted sign and the sampler must refuse to emit,
    rather than handing the draft pipeline a candidate it will reject."""
    from mentors.sampler import Dressing

    def bad_dresser(cell):
        return Dressing(
            predicted_sign="up",  # not a SPEC §7 enum member
            entry_rules="x",
            exit_rules="y",
            kill_criteria=KILL_CRITERIA,
        )

    source = GrammarSampler(space=small_space(), dress=bad_dresser)
    with pytest.raises(GrammarRejected):
        source.next_batch(1)


def test_scaffold_dresser_refuses_to_invent_a_sign_or_a_kill_criterion():
    with pytest.raises(TypeError):
        scaffold_dresser(kill_criteria=KILL_CRITERIA)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        scaffold_dresser(predicted_sign="positive")  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        scaffold_dresser(predicted_sign="positive", kill_criteria=())
    with pytest.raises(ValueError):
        scaffold_dresser(predicted_sign="  ", kill_criteria=KILL_CRITERIA)


def test_scaffold_rules_are_labelled_as_scaffolding():
    candidate = sampler(small_space()).next_batch(1)[0]
    assert candidate.entry_rules.startswith("SCAFFOLD")
    assert candidate.exit_rules.startswith("SCAFFOLD")


def test_a_sampled_candidate_drafts_a_real_linted_manifest(tmp_path):
    """End to end through the gate that actually matters: a candidate drawn
    from the sampler survives ``draft_tribute`` — grammar check, mechanism,
    and the same ``tools.lint_manifests`` pass ``intake`` applies — and lands
    as a DRAFT manifest on disk."""
    candidate = sampler(seed=3).next_batch(1)[0]

    result = draft_tribute(
        candidate,
        llm_client=FakeLlmClient([VALID_MECHANISM_RESPONSE]),
        rate_limiter=RateLimiter(max_per_window=5),
        model_name="claude-sonnet-5",
        tribute_id="T-0900",
        trials_at_entry=37,
        output_dir=tmp_path,
        created=FIXED_CREATED,
        now=FIXED_NOW,
    )

    assert result.manifest_path.exists()
    assert result.frontmatter["status"] == "draft"
    assert result.frontmatter["name"] == candidate.name
    assert result.frontmatter["universe"] == candidate.universe
    assert result.frontmatter["holdout_period"] == "LOCKED"


def test_a_drafted_candidate_is_then_seen_and_not_re_emitted(tmp_path):
    """The loop closes: draft a candidate, read the drafts directory back
    through the manifest seam, and the same structure does not come round
    again."""
    space = AxisSpace(
        signal_families=("carry",),
        universes=("top20_perps",),
        horizons=("8h",),
        conditioning_variables=("unconditional",),
        sizing_schemes=("equal_weight",),
    )
    candidate = sampler(space, seed=0).next_batch(1)[0]
    draft_tribute(
        candidate,
        llm_client=FakeLlmClient([VALID_MECHANISM_RESPONSE]),
        rate_limiter=RateLimiter(max_per_window=5),
        model_name="claude-sonnet-5",
        tribute_id="T-0901",
        trials_at_entry=37,
        output_dir=tmp_path,
        created=FIXED_CREATED,
        now=FIXED_NOW,
    )

    seen = seen_from_manifests([tmp_path])
    assert sampler(space, seed=0, seen=seen).next_batch(5) == ()


# --- the contract the flow consumes -----------------------------------------


def test_it_satisfies_the_candidate_source_protocol_without_flows_changing():
    """``flows/mentor_flow.py`` must be able to consume this with no edits.
    Checked structurally against the real Protocol, so renaming the method or
    changing its arity fails here."""
    from flows.contracts import CandidateSource

    source = sampler(small_space())
    for name, member in vars(CandidateSource).items():
        if name.startswith("_") or not callable(member):
            continue
        assert hasattr(source, name), f"CandidateSource requires {name}()"
        expected = list(inspect.signature(member).parameters)[1:]
        actual = list(inspect.signature(getattr(source, name)).parameters)
        assert actual == expected, f"{name}() signature must match the Protocol"


def test_the_flow_draws_within_the_remaining_weekly_cap():
    """``draft_batch`` calls ``next_batch(remaining)`` — the sampler must
    honour the limit exactly, since every extra candidate is a trial."""
    assert len(sampler(seed=0).next_batch(2)) == 2
    assert len(sampler(seed=0).next_batch(5)) == 5


def test_production_defaults_are_still_not_wired_to_this_sampler():
    """Pointing a live Mentor loop at a sampler is a human decision
    (CLAUDE.md); shipping the sampler must not silently make it the default.
    This test is the tripwire for that being done by accident."""
    source = (REPO_ROOT / "flows" / "mentor_flow.py").read_text(encoding="utf-8")
    assert "_NotBuilt(\"a SPEC §10 grammar candidate sampler\")" in source
    assert "GrammarSampler" not in source
