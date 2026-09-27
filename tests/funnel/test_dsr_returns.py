"""D-198: the series the DSR gate scored is kept, and reads back fail-closed.

RULES §2 makes DSR >= 0.80 a standing condition; ``flows.dsr_recheck_flow``
(D-185) can only recompute it from the full per-period series. These tests
pin that a funnel run files that exact series — the one that reproduces the
verdict's DSR — and that anything that does not reproduce it is refused.
"""
from __future__ import annotations

import json

import pytest

from flows.dsr_recheck_flow import recheck_batch
from funnel import dsr_returns as codec
from funnel.rehearsal import honest_sweep
from funnel.stages import StageName
from gamemaker.deflation import deflated_sharpe_ratio
from tests.flows.fakes import FakeAlerter, fixed_clock
from tests.funnel.fakes import build_rig


def _stored_stats(tmp_path, tribute_id="T-0981"):
    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id=tribute_id, with_store=True)
    record = rig.run()
    rows = rig.supabase.rows("verdicts")
    assert len(rows) == 1
    # What Supabase hands back is JSON; round-trip it the way the column does.
    return record, rows[0], json.loads(json.dumps(rows[0]["stats"]))


def _dsr_gate(stats):
    return next(g for g in stats["gates"] if g["gate"] == "dsr")


def test_a_funnel_run_files_the_judged_series_in_the_verdict_stats(tmp_path):
    record, row, stats = _stored_stats(tmp_path)
    payload = stats[codec.STATS_KEY]
    gate = _dsr_gate(stats)

    assert payload["schema"] == codec.SCHEMA
    assert payload["n_obs"] == gate["detail"]["n_obs"] == len(payload["values"])
    assert payload["n_trials_at_judgment"] == row["n_trials"]
    assert payload["dsr_at_judgment"] == pytest.approx(row["dsr"], abs=0)
    assert payload["source"] == stats["metadata"]["dsr_returns_source"]

    values, why_not = codec.decode(payload)
    assert why_not == ""
    again = deflated_sharpe_ratio(
        values, n_trials=row["n_trials"], sr_variance=gate["detail"]["sr_variance"]
    )
    assert again.dsr == pytest.approx(row["dsr"], abs=1e-12)


def test_the_series_is_filed_under_the_gauntlet_stage_and_not_as_a_stage(tmp_path):
    record, _, _ = _stored_stats(tmp_path)
    gauntlet = record.stage(StageName.GAUNTLET)
    assert codec.ARTIFACT_KEY in gauntlet.artifact_keys
    assert record.artifact(codec.ARTIFACT_KEY).stage is StageName.GAUNTLET
    assert "DSR_RETURNS" not in StageName.__members__


def test_the_serialized_verdict_is_unchanged_by_carrying_the_series(tmp_path):
    from dataclasses import replace

    from gamemaker.gauntlet import run_gauntlet

    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0982")
    verdict = run_gauntlet(rig.funnel.sweep_runner.run().sweep_output)
    assert verdict.dsr_returns is not None
    assert len(verdict.dsr_returns) == _dsr_gate(verdict.to_dict())["detail"]["n_obs"]
    assert '"dsr_returns":' not in json.dumps(verdict.to_dict())
    assert replace(verdict, dsr_returns=None) == verdict
    assert "dsr_returns=" not in repr(verdict)


# -- decode is fail-closed ----------------------------------------------------


def test_decode_refuses_a_missing_payload_and_says_why():
    values, why = codec.decode(None)
    assert values is None and "judged before D-198" in why


@pytest.mark.parametrize(
    "mutate, expect",
    [
        (lambda p: p.update(schema="dsr_returns/v0"), "is not dsr_returns/v1"),
        (lambda p: p.update(values=[]), "no values"),
        (lambda p: p["values"].__setitem__(0, "x"), "non-numeric"),
        (lambda p: p.update(n_obs=p["n_obs"] + 1), "n_obs"),
        (lambda p: p["values"].__setitem__(0, p["values"][0] + 1e-3), "sha256"),
    ],
)
def test_decode_refuses_a_malformed_or_tampered_payload(tmp_path, mutate, expect):
    _, _, stats = _stored_stats(tmp_path)
    payload = stats[codec.STATS_KEY]
    mutate(payload)
    values, why = codec.decode(payload)
    assert values is None
    assert expect in why


def test_decode_refuses_a_consistent_series_that_is_not_the_one_judged(tmp_path):
    """Re-hashed after tampering: well-formed, but it no longer reproduces the
    DSR the verdict recorded, so it is not the series that was judged."""
    _, _, stats = _stored_stats(tmp_path)
    payload = stats[codec.STATS_KEY]
    payload["values"] = [-v for v in payload["values"]]
    payload["sha256"] = codec._digest(payload["values"])
    values, why = codec.decode(payload)
    assert values is None
    assert "not the series that was judged" in why


def test_encode_keeps_nothing_when_the_series_is_not_finite():
    class _V:
        dsr_returns = (0.01, float("nan"))
        gates = ()
        metadata = {}

    assert codec.encode(_V()) is None


# -- the re-check consumes it -------------------------------------------------


class _Counter:
    def __init__(self, n):
        self.n = n

    def trial_count(self, *, family, district):
        return self.n


class _Source:
    def __init__(self, rows):
        self.rows = rows

    def judged_tributes(self):
        return list(self.rows)


def _row_like_production(tribute_id, row, stats):
    """What ``default_dependencies``' source builds from one stored verdict."""
    returns, why_not = codec.decode(stats.get(codec.STATS_KEY))
    return {
        "tribute_id": tribute_id,
        "family": "carry",
        "district": "D1",
        "n_trials": row["n_trials"],
        "dsr": row["dsr"],
        "dsr_detail": _dsr_gate(stats)["detail"],
        "returns": returns,
        "returns_note": why_not or None,
    }


def test_the_recheck_rescores_a_persisted_series_at_todays_n(tmp_path):
    _, row, stats = _stored_stats(tmp_path)
    source = _Source([_row_like_production("T-0981", row, stats)])

    same_n = recheck_batch(source, _Counter(row["n_trials"]), FakeAlerter(), clock=fixed_clock())
    outcome = same_n.outcomes[0]
    assert outcome.status != "unreadable"
    assert outcome.dsr_today == pytest.approx(row["dsr"], abs=1e-12)

    more = recheck_batch(source, _Counter(row["n_trials"] * 50), FakeAlerter(), clock=fixed_clock())
    assert more.outcomes[0].dsr_today < same_n.outcomes[0].dsr_today  # the bar rose


def test_the_recheck_reports_why_a_series_was_refused(tmp_path):
    _, row, stats = _stored_stats(tmp_path)
    stats[codec.STATS_KEY]["sha256"] = "0" * 64
    source = _Source([_row_like_production("T-0981", row, stats)])
    result = recheck_batch(source, _Counter(row["n_trials"]), FakeAlerter(), clock=fixed_clock())
    outcome = result.outcomes[0]
    assert outcome.status == "unreadable"
    assert "sha256" in outcome.detail
    assert "reported, not re-scored" in outcome.detail
