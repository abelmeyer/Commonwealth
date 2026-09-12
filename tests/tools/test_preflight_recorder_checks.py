"""The preflight checks added for trial #1: the feeds, the tape, the two settings.

These three answer questions the original eleven could not, and each exists
because the answer it gives differs from the answer its neighbour gives:

* ``check_recorder`` asks systemd whether a PROCESS exists. ``check_recorder_feeds``
  asks the tape whether ROWS exist. On 2026-09-12 those disagreed for nineteen
  days — the unit was `activating`, a crash loop by construction (D-150), while
  nothing reached the store. A preflight that only asks the first question
  reports a healthy recorder that has recorded nothing.
* ``check_tribute_tape`` narrows to the one channel T-0002 reads. The manifest
  computes OFI "on EventContext trade events only", and since D-144 the
  recorder does not record a book at all, so the book's health is not this
  tribute's question and must not colour its answer.
* ``check_audit_credentials`` reports two settings as ABSENT rather than
  guessing at them — and reports PRESENCE only. A preflight that printed an API
  key into a terminal would be a worse failure than the one it is checking for.

Every test drives the checks with a hand-built snapshot in ``tmp_path``. None
opens a store, reads ``.env``, reaches a network, or sets an environment
variable.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from tools import preflight_first_trial as P

UTC = dt.timezone.utc

#: "Now" for these tests: the day the rehearsal ran, with the recorder down
#: since 2026-08-24 — the real situation the checks were written for.
NOW = dt.datetime(2026, 9, 12, 12, 0, tzinfo=UTC)
LAST_ROW = "2026-08-24T03:11:00Z"


def _feed(symbol="BTC-USD", channel="trades", state="live", *,
          expected=True, last=None, venue="KRAKEN"):
    feed = {"venue": venue, "channel": channel, "symbol": symbol,
            "expected": expected, "state": state, "tolerance_seconds": 120.0}
    if last is not None:
        feed["last_known_utc"] = last
    return feed


def _snapshot(tmp_path: Path, feeds, *, status="live", note="") -> Path:
    path = tmp_path / "recorder.json"
    payload = {
        "schema_version": 1,
        "name": "recorder",
        "provenance": {"generated_at_utc": "2026-09-12T12:00:00Z", "status": status,
                       "as_of": "2026-09-12T12:00:00Z", "note": note},
        "data": {"feeds": list(feeds)},
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _context(tmp_path: Path, snapshot: Path = None, *, env_file: Path = None,
             now: dt.datetime = NOW) -> P.Context:
    return P.Context(
        repo_root=P.REPO_ROOT,
        now=now,
        manifest_path=P.REPO_ROOT / P.DEFAULT_MANIFEST,
        qc_dir=tmp_path / "qc",
        skip_tests=True,
        recorder_snapshot=snapshot if snapshot is not None else tmp_path / "recorder.json",
        env_file=env_file if env_file is not None else tmp_path / "absent.env",
    )


# ---------------------------------------------------------------------------
# Reading the snapshot at all
# ---------------------------------------------------------------------------


def test_a_missing_snapshot_is_unknown_never_a_pass_and_never_a_failure(tmp_path):
    """"We could not look" is not "the recorder has never written" (D-149)."""
    result = P.check_recorder_feeds(_context(tmp_path))

    assert result.status == P.UNKNOWN
    assert "no" in result.headline and "recorder.json" in result.headline


def test_a_corrupt_snapshot_is_unknown_with_the_reason(tmp_path):
    path = tmp_path / "recorder.json"
    path.write_text("{not json", encoding="utf-8")

    payload, problem = P.read_recorder_snapshot(path)

    assert payload is None and "not valid JSON" in problem


def test_an_unavailable_snapshot_stays_unknown(tmp_path):
    """The snapshot's own honesty rule, honoured rather than reinterpreted."""
    snapshot = _snapshot(tmp_path, [], status="unavailable",
                         note="no data/arctic/ store on this machine")
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.UNKNOWN
    assert "no data/arctic/ store" in result.headline


def test_an_empty_store_blocks_because_that_one_was_actually_checked(tmp_path):
    """``empty`` and ``unavailable`` are never collapsed (CONTRACT rule 3)."""
    snapshot = _snapshot(tmp_path, [], status="empty", note="the store lists no feed")
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.STOP
    assert "NO feed" in result.headline


# ---------------------------------------------------------------------------
# Is the recorder actually recording?
# ---------------------------------------------------------------------------


def test_all_feeds_live_passes(tmp_path):
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", state="live", last="2026-09-12T11:59:00Z"),
        _feed("ETH-USD", state="live", last="2026-09-12T11:59:00Z"),
    ])
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.OK
    assert "2 expected feeds" in result.headline


def test_a_silent_feed_blocks_and_names_the_date_nothing_has_been_recorded_since(tmp_path):
    """The operator should not have to convert an age into a date themselves."""
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", state="silent", last=LAST_ROW),
        _feed("ETH-USD", state="live", last="2026-09-12T11:59:00Z"),
    ])
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.STOP
    assert "1 of 2" in result.headline
    assert P.RECORDER_DOWN_SINCE in " ".join(result.fix)


def test_a_feed_that_never_wrote_counts_as_dead(tmp_path):
    snapshot = _snapshot(tmp_path, [_feed("SOL-USD", state="never")])
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.STOP
    assert "no row ever" in " ".join(result.detail)


def test_a_paused_channel_is_a_decision_not_an_outage(tmp_path):
    """``off`` is C25's fix at the source (D-149) — it must not read as silence."""
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", channel="l2_book", state="off"),
        _feed("BTC-USD", channel="trades", state="live", last="2026-09-12T11:59:00Z"),
    ])
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.OK


def test_a_late_feed_is_a_caveat_not_a_block(tmp_path):
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", state="late", last="2026-09-12T11:00:00Z"),
    ])
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.WARN


def test_unexpected_feeds_do_not_colour_the_verdict(tmp_path):
    """Only the declared universe is the question; extras on disk are not."""
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", state="live", last="2026-09-12T11:59:00Z"),
        _feed("DOGE-USD", state="silent", expected=False, last=LAST_ROW),
    ])
    result = P.check_recorder_feeds(_context(tmp_path, snapshot))

    assert result.status == P.OK


def test_summarize_feeds_ignores_unexpected_and_can_narrow_to_a_channel():
    feeds = [_feed("BTC-USD", "trades", "live"), _feed("BTC-USD", "l2_book", "off"),
             _feed("X", "trades", "silent", expected=False)]

    assert set(P.summarize_feeds(feeds)) == {"live", "off"}
    assert set(P.summarize_feeds(feeds, channel="trades")) == {"live"}


# ---------------------------------------------------------------------------
# Does the tape cover what T-0002 would read?
# ---------------------------------------------------------------------------


def test_the_tape_check_asks_about_trades_and_ignores_the_book(tmp_path):
    """T-0002 computes OFI on trade events only; a dead book is not its problem."""
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", "trades", "live", last="2026-09-12T11:59:00Z"),
        _feed("BTC-USD", "l2_book", "silent", last="2026-07-01T00:00:00Z"),
    ])
    result = P.check_tribute_tape(_context(tmp_path, snapshot))

    assert result.status == P.OK
    assert result.data["channel"] == "trades"


def test_a_stopped_trades_tape_blocks_and_says_how_long_ago(tmp_path):
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", "trades", "silent", last=LAST_ROW),
        _feed("ETH-USD", "trades", "silent", last=LAST_ROW),
    ])
    result = P.check_tribute_tape(_context(tmp_path, snapshot))

    assert result.status == P.STOP
    assert "2026-08-24" in result.headline
    assert "19 days ago" in result.headline


def test_a_stopped_tape_warns_that_the_holdout_would_be_empty(tmp_path):
    """The methodological point, not just the operational one.

    The forward holdout starts at the registration instant and gets exactly one
    judgment run (RULES §1). Registering into a dead recorder buys a holdout
    with nothing in it, and that cannot be undone by fixing the recorder later.
    """
    snapshot = _snapshot(tmp_path, [_feed("BTC-USD", "trades", "silent", last=LAST_ROW)])
    result = P.check_tribute_tape(_context(tmp_path, snapshot))

    blob = " ".join(result.detail + result.fix).lower()
    assert "holdout" in blob
    assert "empty" in blob or "nothing" in blob
    assert "before registering" in blob


def test_no_trades_feed_at_all_blocks(tmp_path):
    snapshot = _snapshot(tmp_path, [_feed("BTC-USD", "l2_book", "live", last=LAST_ROW)])
    result = P.check_tribute_tape(_context(tmp_path, snapshot))

    assert result.status == P.STOP
    assert "no expected trades feed" in result.headline


def test_a_tape_that_never_recorded_anything_blocks_distinctly(tmp_path):
    snapshot = _snapshot(tmp_path, [_feed("BTC-USD", "trades", "never")])
    result = P.check_tribute_tape(_context(tmp_path, snapshot))

    assert result.status == P.STOP
    assert "EVER" in result.headline


def test_the_newest_print_is_reported_when_the_tape_is_current(tmp_path):
    snapshot = _snapshot(tmp_path, [
        _feed("BTC-USD", "trades", "live", last="2026-09-12T11:00:00Z"),
        _feed("ETH-USD", "trades", "live", last="2026-09-12T11:59:00Z"),
    ])
    result = P.check_tribute_tape(_context(tmp_path, snapshot))

    assert result.status == P.OK
    assert "2026-09-12 11:59" in result.headline, "the newest across feeds, not the first"


# ---------------------------------------------------------------------------
# The two settings the gauntlet needs
# ---------------------------------------------------------------------------


def test_both_settings_absent_blocks_and_names_them(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)

    result = P.check_audit_credentials(_context(tmp_path))

    assert result.status == P.STOP
    assert "ANTHROPIC_API_KEY" in result.headline
    assert "LLMCLIENTS_LIVE_ENABLED" in result.headline


def test_absence_is_reported_as_absent_not_guessed(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)

    result = P.check_audit_credentials(_context(tmp_path))

    assert result.data["missing"] == list(P.AUDIT_ENV_VARS)
    assert "ABSENT" in " ".join(result.detail)


def test_the_check_distinguishes_registration_from_the_gauntlet(tmp_path, monkeypatch):
    """Registration needs neither setting; the gauntlet needs both. Say so."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)

    result = P.check_audit_credentials(_context(tmp_path))
    blob = " ".join(result.detail)

    assert "intake.register" in blob and "funnel.run" in blob


def test_a_setting_present_in_the_environment_is_seen(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)

    result = P.check_audit_credentials(_context(tmp_path))

    assert result.status == P.STOP
    assert result.data["missing"] == ["LLMCLIENTS_LIVE_ENABLED"]


def test_a_setting_present_only_in_dotenv_is_seen(tmp_path, monkeypatch):
    """``AnthropicClientConfig`` reads ``.env``, so presence there is a real answer."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-secret\nLLMCLIENTS_LIVE_ENABLED=true\n",
                   encoding="utf-8")

    result = P.check_audit_credentials(_context(tmp_path, env_file=env))

    assert result.status == P.OK
    assert result.data["missing"] == []


def test_the_value_is_never_carried_anywhere_in_the_result(tmp_path, monkeypatch):
    """THE point of this check's shape: presence is reported, the secret is not."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-THE-ACTUAL-SECRET")
    monkeypatch.setenv("LLMCLIENTS_LIVE_ENABLED", "true")
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-ant-ALSO-SECRET\n", encoding="utf-8")

    result = P.check_audit_credentials(_context(tmp_path, env_file=env))
    rendered = json.dumps(result.as_dict())

    assert "THE-ACTUAL-SECRET" not in rendered
    assert "ALSO-SECRET" not in rendered
    assert "sk-ant" not in rendered


def test_a_commented_out_setting_does_not_count_as_present(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    env = tmp_path / ".env"
    env.write_text("# ANTHROPIC_API_KEY=sk-not-really\n", encoding="utf-8")

    result = P.check_audit_credentials(_context(tmp_path, env_file=env))

    assert "ANTHROPIC_API_KEY" in result.data["missing"]


def test_env_var_presence_reports_only_booleans():
    presence = P.env_var_presence(("A", "B"), {"A": "value"}, "B=other\n")

    assert presence == {"A": {"in_environment": True, "in_env_file": False},
                        "B": {"in_environment": False, "in_env_file": True}}


def test_an_export_prefixed_setting_is_seen():
    presence = P.env_var_presence(("A",), {}, "export A=1\n")

    assert presence["A"]["in_env_file"] is True


def test_a_similarly_named_setting_is_not_mistaken_for_the_real_one():
    presence = P.env_var_presence(("ANTHROPIC_API_KEY",), {},
                                  "MY_ANTHROPIC_API_KEY=x\n")

    assert presence["ANTHROPIC_API_KEY"]["in_env_file"] is False


# ---------------------------------------------------------------------------
# Every check says which machine can answer it
# ---------------------------------------------------------------------------


def test_every_registered_check_has_a_machine(tmp_path):
    """A red line with no machine reads as "broken" when it means "ask elsewhere"."""
    for fn, _required in P.CHECKS:
        key = getattr(fn, "__name__", "")
        assert key, "a check with no name"

    ctx = _context(tmp_path)
    results = P.run_checks(ctx, checks=P.CHECKS)
    for result, _required in results:
        assert result.machine, f"{result.key} does not say which machine can answer it"


def test_the_machine_table_covers_every_check_key(tmp_path):
    """A new check must not silently inherit the generic 'any checkout' answer."""
    ctx = _context(tmp_path)
    keys = {r.key for r, _ in P.run_checks(ctx, checks=P.CHECKS)}

    assert keys <= set(P.MACHINE_BY_KEY), (
        f"check keys with no entry in MACHINE_BY_KEY: {sorted(keys - set(P.MACHINE_BY_KEY))}"
    )


def test_the_new_checks_are_all_blocking(tmp_path):
    """An unanswered question about the tape must not read READY."""
    required_by_name = {getattr(fn, "__name__", ""): req for fn, req in P.CHECKS}

    for name in ("check_recorder_feeds", "check_tribute_tape", "check_audit_credentials"):
        assert required_by_name.get(name) is True, f"{name} is not load-bearing"


# --- the Supabase expectation: registration vs the deferred phases -----------
#
# D-148 established on the record that none of the six unapplied migrations
# blocks a registration or a verdict write. The first version of this check
# derived its expectation from every migration file and STOPped on five
# Phase 5-7 tables — a preflight contradicting its own project's decision, and
# an operator told to apply migrations deliberately deferred.

def _supabase_probe(monkeypatch, absent):
    """Drive check_supabase with credentials and a scripted table probe."""
    import tools.preflight_first_trial as P

    class _Config:
        supabase_url = "https://example.supabase.co"
        supabase_service_key = "service-key-never-printed"

    import intake.config
    monkeypatch.setattr(intake.config, "IntakeConfig", lambda *a, **k: _Config())
    monkeypatch.setattr(
        P, "expected_tables",
        lambda _dir: list(P.REGISTRATION_TABLES) + ["pods", "allocations", "regime_readings"],
    )
    monkeypatch.setattr(
        P, "_http_get_status",
        lambda url, headers: 404 if any(f"/{t}?" in url for t in absent) else 200,
    )
    return P


def test_missing_later_phase_tables_are_a_caveat_not_a_stop(monkeypatch, tmp_path):
    P = _supabase_probe(monkeypatch, absent=["pods", "allocations", "regime_readings"])
    result = P.check_supabase(_context(tmp_path))
    assert result.status == P.WARN, "the deferred Phase 5-7 tables must not block trial #1"
    assert "later-phase" in result.headline
    assert result.data["blocking_absent"] == []
    assert set(result.data["deferred_absent"]) == {"pods", "allocations", "regime_readings"}


def test_a_missing_registration_table_still_stops_the_run(monkeypatch, tmp_path):
    P = _supabase_probe(monkeypatch, absent=["verdicts"])
    result = P.check_supabase(_context(tmp_path))
    assert result.status == P.STOP, "a table the registration itself writes is blocking"
    assert result.data["blocking_absent"] == ["verdicts"]


def test_a_complete_schema_passes(monkeypatch, tmp_path):
    P = _supabase_probe(monkeypatch, absent=[])
    assert P.check_supabase(_context(tmp_path)).status == P.OK
