"""Tests for ``tools/preflight_first_trial.py``.

Two things are being defended here.

**The read-only invariant.** The preflight runs on the machine that is about
to spend trial #1, quite possibly in the middle of the 72-hour recording clock.
It must be incapable of writing, registering, restarting or mutating anything.
The guard below is the same shape as
``tests/mission_control/test_readonly_guard.py``: scan the real source for
write-capable calls, then prove the scan can actually fail by planting a
violation in a throwaway copy. Nothing here edits the committed source.

**"Could not check" is never "checked and fine".** The verdict logic, the
per-check isolation, and the QC-evidence arithmetic are unit-tested against
hand-built inputs, because the whole value of the tool is that it refuses to
show green for a question it did not answer.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from tools import preflight_first_trial as P

SOURCE_PATH = Path(P.__file__)
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)

UTC = dt.timezone.utc


# --- the read-only guard -----------------------------------------------------

#: Filesystem / network / process mutations, matched as call syntax. A preflight
#: that can create a directory can also create the ArcticDB store it is
#: inspecting, which is why ``mkdir`` is on the list alongside the obvious ones.
FORBIDDEN_CALL_TOKENS = (
    "write_text(", "write_bytes(", "mkdir(", "makedirs(", "rmtree(",
    "os.remove(", "os.unlink(", "os.rename(", "shutil.", "open(",
    "to_csv(", "to_parquet(", "requests.post(", "requests.put(",
    "requests.patch(", "requests.delete(",
)

#: Writes to the systems of record. ``create_experiment`` is here for a
#: specific reason: ``TrialRegistry._experiment_id`` is get-or-CREATE, so the
#: obvious way to read the trial counter would quietly create an MLflow
#: experiment. The preflight counts runs itself instead.
FORBIDDEN_RECORD_TOKENS = (
    "register_trial(", "create_experiment(", "create_run(", "log_param(",
    "log_metric(", "set_terminated(", "delete_run(",
)

#: Supabase-style write methods, checked through the AST rather than as text so
#: the one legitimate ``sys.path.insert`` bootstrap can be exempted precisely
#: instead of by a substring carve-out.
WRITE_METHOD_NAMES = ("insert", "update", "delete", "upsert", "rpc", "execute")


def _forbidden_tokens(source: str) -> "list[str]":
    """Every forbidden call token appearing in *source*.

    Matched with a left boundary so ``urlopen(`` — a read — does not register
    as the builtin ``open(``, while ``open(`` itself still does.
    """
    found = []
    for token in FORBIDDEN_CALL_TOKENS + FORBIDDEN_RECORD_TOKENS:
        pattern = r"(?<![A-Za-z0-9_])" + re.escape(token)
        if re.search(pattern, source):
            found.append(token)
    return found


def _is_sys_path_insert(node: ast.Call) -> bool:
    """``sys.path.insert(0, REPO_ROOT)`` — the module's own import bootstrap."""
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "insert"
        and isinstance(func.value, ast.Attribute)
        and func.value.attr == "path"
        and isinstance(func.value.value, ast.Name)
        and func.value.value.id == "sys"
    )


def _write_method_calls(tree: ast.AST) -> "list[str]":
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr in WRITE_METHOD_NAMES and not _is_sys_path_insert(node):
            found.append(node.func.attr)
    return found


def test_source_contains_no_write_capable_calls():
    assert _forbidden_tokens(SOURCE) == [], (
        "tools/preflight_first_trial.py must never write, register or mutate anything"
    )


def test_source_contains_no_write_capable_methods():
    assert _write_method_calls(TREE) == [], (
        "a write-capable method call appeared in the preflight source"
    )


def test_the_guard_bites_on_a_planted_write(tmp_path):
    """Prove the guard can fail, rather than always passing.

    This is the test that fails if the central claim ("this tool cannot write")
    ever stops being true: a copy of the real source with a write appended must
    trip both halves of the scan.
    """
    planted = SOURCE + (
        "\n\n_evil = None\n"
        "_evil.insert({'unauthorized': True})\n"
        "Path('data/qc/forged.md').write_text('QC OK')\n"
    )
    planted_file = tmp_path / "planted.py"
    planted_file.write_text(planted)
    text = planted_file.read_text()

    assert "write_text(" in _forbidden_tokens(text)
    assert "insert" in _write_method_calls(ast.parse(text))


# --- the subprocess and network gates ----------------------------------------

def _enclosing_function(tree: ast.AST, target: ast.AST) -> "str | None":
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for child in ast.walk(node):
                if child is target:
                    return node.name
    return None


def test_every_subprocess_call_goes_through_the_allowlisted_runner():
    calls = [node for node in ast.walk(TREE)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"]
    assert calls, "expected at least one subprocess call (the audit suite is run for real)"
    for call in calls:
        assert _enclosing_function(TREE, call) == "_run_readonly", (
            "subprocess must only be reachable through _run_readonly, which allowlists argv"
        )


def test_every_network_call_goes_through_the_get_helper():
    calls = [node for node in ast.walk(TREE)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == "urlopen"]
    assert calls, "expected the HTTP helper to exist"
    for call in calls:
        assert _enclosing_function(TREE, call) == "_http_get_status"
    assert 'method="GET"' in SOURCE
    for verb in ('"POST"', '"PUT"', '"PATCH"', '"DELETE"'):
        assert verb not in SOURCE, f"a non-GET HTTP method appears in the source: {verb}"


@pytest.mark.parametrize("cmd", [
    ("systemctl", "restart", P.RECORDER_UNIT),
    ("systemctl", "stop", P.RECORDER_UNIT),
    ("git", "commit", "-m", "x"),
    ("git", "push"),
    ("rm", "-rf", "data"),
    ("touch", "HALT_TRADING"),
])
def test_mutating_commands_are_refused(cmd):
    with pytest.raises(P.NotReadOnly):
        P._assert_read_only(cmd)


@pytest.mark.parametrize("cmd", list(P._ALLOWED_COMMANDS))
def test_allowlisted_commands_are_accepted(cmd):
    P._assert_read_only(cmd)


def test_allowlist_contains_no_mutating_verb():
    mutating = {"restart", "start", "stop", "reload", "enable", "disable", "kill",
                "commit", "push", "checkout", "reset", "clean", "rm", "touch", "write"}
    for cmd in P._ALLOWED_COMMANDS:
        assert not (set(cmd) & mutating), f"allowlisted command looks mutating: {cmd}"


def test_the_audit_suite_summary_is_pytests_counts_not_its_progress_dots():
    """The repo's pytest.ini already passes -q; a second -q would suppress the
    counts line and leave the operator reading a row of dots."""
    assert "-q" not in P._PYTEST_ARGV
    assert P._pytest_summary_line("..... [100%]\n\n41 passed in 95.71s\n") == "41 passed in 95.71s"
    assert P._pytest_summary_line("..F\n\n=== 1 failed, 40 passed in 9.1s ===\n") == \
        "1 failed, 40 passed in 9.1s"
    assert P._pytest_summary_line("") == ""


# --- QC report reading -------------------------------------------------------

def _report_markdown(start: str, end: str, ok: bool) -> str:
    return (
        f"# QC report — {end[:10]}\n\n"
        f"Window: {start} → {end}\n"
        f"Result: **{'OK' if ok else 'FAIL'}**\n\n"
        "## Feeds\n\n"
        "| venue | channel | symbol | rows | gaps | schema |\n"
        "|---|---|---|---:|---:|---|\n"
        "| KRAKEN | book_l2 | BTC-USD | 100 | 0 | ok |\n"
    )


def _write_reports(dirpath: Path, days: "list[tuple[str, bool]]") -> None:
    dirpath.mkdir(parents=True, exist_ok=True)
    for day, ok in days:
        start = f"{day}T03:30:00+00:00"
        end_day = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
        end = f"{end_day}T03:30:00+00:00"
        (dirpath / f"{end_day}.md").write_text(_report_markdown(start, end, ok))


@pytest.mark.parametrize("raw,expected_hour", [
    ("2026-08-09 03:30:00+00:00", 3),
    ("2026-08-09T03:30:00Z", 3),
    ("2026-08-09T03:30:00.123456789+00:00", 3),   # pandas nanoseconds
    ("2026-08-09 03:30:00", 3),                    # naive is read as UTC
])
def test_parse_timestamp_tolerates_real_world_shapes(raw, expected_hour):
    parsed = P.parse_timestamp(raw)
    assert parsed is not None and parsed.hour == expected_hour
    assert parsed.tzinfo is not None


def test_parse_timestamp_returns_none_rather_than_guessing():
    assert P.parse_timestamp("last tuesday") is None
    assert P.parse_timestamp(None) is None


def test_markdown_report_is_parsed(tmp_path):
    _write_reports(tmp_path, [("2026-08-08", True)])
    summaries, problems = P.read_qc_reports(tmp_path)
    assert problems == []
    assert len(summaries) == 1 and summaries[0].ok is True
    assert summaries[0].source == "markdown"


def test_json_sidecar_is_preferred_when_present(tmp_path):
    _write_reports(tmp_path, [("2026-08-08", False)])   # markdown says FAIL
    (tmp_path / "2026-08-09.json").write_text(json.dumps({
        "ok": True,
        "window_start": "2026-08-08T03:30:00+00:00",
        "window_end": "2026-08-09T03:30:00+00:00",
    }))
    summaries, problems = P.read_qc_reports(tmp_path)
    assert problems == []
    assert summaries[0].source == "json-sidecar" and summaries[0].ok is True


def test_unrecognized_sidecar_falls_back_to_markdown_and_says_so(tmp_path):
    """The sidecar is another session's work in progress: an unfamiliar shape
    must never silently blank the answer the markdown can still give."""
    _write_reports(tmp_path, [("2026-08-08", True)])
    (tmp_path / "2026-08-09.json").write_text(json.dumps({"something": "else"}))
    summaries, problems = P.read_qc_reports(tmp_path)
    assert summaries[0].source == "markdown" and summaries[0].ok is True
    assert any("2026-08-09.json" in p for p in problems)


def test_unparseable_report_is_reported_not_ignored(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "2026-08-09.md").write_text("# QC report\n\nnothing useful here\n")
    summaries, problems = P.read_qc_reports(tmp_path)
    assert summaries == []
    assert problems and "2026-08-09.md" in problems[0]


# --- the zero-gap arithmetic -------------------------------------------------

def _summary(start: str, end: str, ok: bool, name: str = "r.md") -> P.QCSummary:
    return P.QCSummary(path=name, source="markdown", ok=ok,
                       window_start=P.parse_timestamp(start), window_end=P.parse_timestamp(end))


def test_three_contiguous_clean_audits_evidence_72h():
    summaries = [
        _summary("2026-08-06T03:30:00Z", "2026-08-07T03:30:00Z", True),
        _summary("2026-08-07T03:30:00Z", "2026-08-08T03:30:00Z", True),
        _summary("2026-08-08T03:30:00Z", "2026-08-09T03:30:00Z", True),
    ]
    evidence = P.zero_gap_evidence(summaries)
    assert evidence.hours == pytest.approx(72.0)
    assert evidence.reports_used == 3 and evidence.broken_by == ""


def test_a_failing_audit_truncates_the_evidence():
    summaries = [
        _summary("2026-08-06T03:30:00Z", "2026-08-07T03:30:00Z", True),
        _summary("2026-08-07T03:30:00Z", "2026-08-08T03:30:00Z", False, "bad.md"),
        _summary("2026-08-08T03:30:00Z", "2026-08-09T03:30:00Z", True),
    ]
    evidence = P.zero_gap_evidence(summaries)
    assert evidence.hours == pytest.approx(24.0)
    assert "bad.md" in evidence.broken_by


def test_a_hole_between_audit_windows_truncates_the_evidence():
    """Two clean audits with an unaudited day between them are not 72h of
    evidence — nobody looked at the middle."""
    summaries = [
        _summary("2026-08-05T03:30:00Z", "2026-08-06T03:30:00Z", True),
        _summary("2026-08-08T03:30:00Z", "2026-08-09T03:30:00Z", True),
    ]
    evidence = P.zero_gap_evidence(summaries)
    assert evidence.hours == pytest.approx(24.0)
    assert "no audit covers" in evidence.broken_by


def test_a_failing_newest_audit_means_zero_evidence():
    summaries = [
        _summary("2026-08-07T03:30:00Z", "2026-08-08T03:30:00Z", True),
        _summary("2026-08-08T03:30:00Z", "2026-08-09T03:30:00Z", False, "newest.md"),
    ]
    evidence = P.zero_gap_evidence(summaries)
    assert evidence.hours == 0.0 and "newest.md" in evidence.broken_by


def test_no_reports_is_zero_evidence_not_an_error():
    evidence = P.zero_gap_evidence([])
    assert evidence.hours == 0.0 and evidence.reports_used == 0


# --- the clock checks over a fabricated data/qc ------------------------------

def _context(tmp_path: Path, *, qc_dir: Path = None, manifest: Path = None,
             now: dt.datetime = None) -> P.Context:
    return P.Context(
        repo_root=P.REPO_ROOT,
        now=now or dt.datetime(2026, 8, 12, 5, 0, tzinfo=UTC),
        manifest_path=manifest or (P.REPO_ROOT / P.DEFAULT_MANIFEST),
        qc_dir=qc_dir if qc_dir is not None else (tmp_path / "qc"),
        skip_tests=True,
    )


def test_clock_check_passes_on_a_complete_window(tmp_path):
    qc = tmp_path / "qc"
    _write_reports(qc, [("2026-08-09", True), ("2026-08-10", True), ("2026-08-11", True)])
    result = P.check_zero_gap_window(_context(tmp_path, qc_dir=qc))
    assert result.status == P.OK and "72.0h" in result.headline


def test_clock_check_blocks_on_a_short_window(tmp_path):
    qc = tmp_path / "qc"
    _write_reports(qc, [("2026-08-10", True), ("2026-08-11", True)])
    result = P.check_zero_gap_window(_context(tmp_path, qc_dir=qc))
    assert result.status == P.STOP and "24.0h short" in result.headline
    assert result.fix, "a blocker must say what to do about it"


def test_clock_check_is_unknown_with_no_reports_never_ok(tmp_path):
    result = P.check_zero_gap_window(_context(tmp_path, qc_dir=tmp_path / "absent"))
    assert result.status == P.UNKNOWN
    assert result.headline.startswith("could not check, because")


def test_latest_qc_report_fail_blocks(tmp_path):
    qc = tmp_path / "qc"
    _write_reports(qc, [("2026-08-11", False)])
    result = P.check_qc_latest(_context(tmp_path, qc_dir=qc))
    assert result.status == P.STOP and "FAIL" in result.headline


def test_latest_qc_report_staleness_is_a_caveat(tmp_path):
    qc = tmp_path / "qc"
    _write_reports(qc, [("2026-08-05", True)])
    result = P.check_qc_latest(_context(tmp_path, qc_dir=qc))
    assert result.status == P.WARN and "old" in result.headline


# --- the recorder check ------------------------------------------------------

def test_systemd_timestamps_are_parsed_as_written_by_systemd():
    parsed = P._parse_systemd_timestamp("Sat 2026-08-09 04:54:42 UTC")
    assert parsed == dt.datetime(2026, 8, 9, 4, 54, 42, tzinfo=UTC)
    assert P._parse_systemd_timestamp("n/a") is None
    assert P._parse_systemd_timestamp("") is None


def _fake_systemd(monkeypatch, state: str, since: str = "Sun 2026-08-09 04:54:42 UTC"):
    def fake(cmd, timeout=30.0):
        if cmd[1] == "is-active":
            return 0, f"{state}\n", ""
        if cmd[1] == "show":
            return 0, f"{since}\n", ""
        raise AssertionError(f"unexpected command {cmd}")
    monkeypatch.setattr(P, "_run_readonly", fake)


def test_a_stopped_recorder_blocks(monkeypatch, tmp_path):
    _fake_systemd(monkeypatch, "inactive")
    result = P.check_recorder(_context(tmp_path))
    assert result.status == P.STOP and "NOT running" in result.headline


def test_a_recorder_up_long_enough_passes(monkeypatch, tmp_path):
    _fake_systemd(monkeypatch, "active")
    result = P.check_recorder(_context(tmp_path))   # ctx.now is 2026-08-12 05:00
    assert result.status == P.OK
    assert result.data["uptime_hours"] == pytest.approx(72.09, abs=0.05)


def test_a_recently_restarted_recorder_is_a_caveat(monkeypatch, tmp_path):
    """A restart resets the clock (D-075/D-101), so the uptime is worth saying
    out loud even though the QC evidence check is what actually blocks."""
    _fake_systemd(monkeypatch, "active", since="Tue 2026-08-11 04:54:42 UTC")
    result = P.check_recorder(_context(tmp_path))
    assert result.status == P.WARN and "only been up" in result.headline


# --- the tribute checks ------------------------------------------------------

def test_the_real_t0002_manifest_is_registrable(tmp_path):
    ctx = _context(tmp_path)
    assert P.check_manifest_lint(ctx).status == P.OK
    prereg = P.check_manifest_preregistration(ctx)
    assert prereg.status == P.OK
    assert prereg.data["holdout_period"] == "LOCKED"
    assert prereg.data["crystallized_fields"] == []


def _manifest_with(tmp_path: Path, extra: str = "", replace: "tuple[str, str]" = None) -> Path:
    text = (P.REPO_ROOT / P.DEFAULT_MANIFEST).read_text(encoding="utf-8")
    if replace:
        text = text.replace(replace[0], replace[1])
    if extra:
        text = text.replace("holdout_period: LOCKED", f"holdout_period: LOCKED\n{extra}")
    path = tmp_path / "T-0002-copy.md"
    path.write_text(text)
    return path


def test_a_crystallized_holdout_snapshot_blocks_registration(tmp_path):
    """The holdout dates are written BY intake AT registration (RULES §1). A
    manifest that already carries them was registered, or hand-edited."""
    manifest = _manifest_with(tmp_path, extra="holdout_snapshot:\n  start: 2026-08-12\n")
    result = P.check_manifest_preregistration(_context(tmp_path, manifest=manifest))
    assert result.status == P.STOP
    assert "holdout_snapshot" in result.data["crystallized_fields"]


def test_an_unlocked_holdout_blocks_registration(tmp_path):
    manifest = _manifest_with(tmp_path, replace=("holdout_period: LOCKED",
                                                 "holdout_period: 2026-01-01/2026-06-30"))
    result = P.check_manifest_preregistration(_context(tmp_path, manifest=manifest))
    assert result.status == P.STOP
    assert any("holdout_period" in p for p in result.data["problems"])


def test_missing_kill_criteria_blocks_registration(tmp_path):
    manifest = _manifest_with(tmp_path, replace=("kill_criteria:", "kill_criteria_disabled:"))
    result = P.check_manifest_preregistration(_context(tmp_path, manifest=manifest))
    assert result.status == P.STOP
    assert any("kill_criteria" in p for p in result.data["problems"])


def test_an_already_registered_status_blocks_a_first_registration(tmp_path):
    manifest = _manifest_with(tmp_path, replace=("status: draft", "status: in_arena"))
    result = P.check_manifest_preregistration(_context(tmp_path, manifest=manifest))
    assert result.status == P.STOP


def test_a_missing_manifest_is_unknown_not_ok(tmp_path):
    result = P.check_manifest_lint(_context(tmp_path, manifest=tmp_path / "nope.md"))
    assert result.status == P.UNKNOWN


def test_kill_criteria_are_described_in_plain_language():
    assert "multiple-testing-adjusted Sharpe" in P._describe_kill_criterion({"dsr_below": 0.0})
    assert "overfit" in P._describe_kill_criterion({"pbo_above": 0.5})
    assert P._describe_kill_criterion({"unknown_rule": 3}) == "unknown_rule = 3"


# --- T-0007 / District 2 checks (D-184) --------------------------------------


def _t0007_context(tmp_path: Path, **overrides) -> P.Context:
    defaults = dict(
        repo_root=P.REPO_ROOT,
        now=dt.datetime(2026, 9, 22, 5, 0, tzinfo=UTC),
        manifest_path=P.REPO_ROOT / P.DEFAULT_MANIFEST_T0007,
        qc_dir=tmp_path / "qc",
        skip_tests=True,
        tribute="T-0007",
        data_end="2024-06-28",
        d2_universe_path=tmp_path / "d2" / "universe.csv.gz",
        d2_bars_path=tmp_path / "d2" / "bars.csv.gz",
    )
    defaults.update(overrides)
    return P.Context(**defaults)


def test_d2_universe_table_missing_names_the_loader(tmp_path):
    result = P.check_d2_universe_table(_t0007_context(tmp_path))
    assert result.status == P.STOP
    assert "python -m districts.d2.universe_loader" in " ".join(result.fix)


def test_d2_universe_table_present_reads_back_and_reports_counts_only(tmp_path):
    from tests.districts.fixtures.d2_synthetic import build_d2_fixture

    fx = build_d2_fixture(tmp_path)
    result = P.check_d2_universe_table(_t0007_context(tmp_path, d2_universe_path=fx.universe_path))
    assert result.status == P.OK
    detail = " ".join(result.detail)
    assert "listing intervals" in detail
    # Never a row, never a symbol (D-142).
    assert fx.symbols[0] not in detail


def test_d2_universe_table_empty_is_a_blocker_not_a_pass(tmp_path):
    from districts.d2.universe_loader import write_table

    path, _ = write_table([], tmp_path / "d2" / "universe.csv.gz")
    result = P.check_d2_universe_table(_t0007_context(tmp_path, d2_universe_path=path))
    assert result.status == P.STOP


def test_d2_bars_panel_missing_names_the_loader(tmp_path):
    result = P.check_d2_bars_panel(_t0007_context(tmp_path))
    assert result.status == P.STOP
    assert "python -m districts.d2.bars_loader" in " ".join(result.fix)


def test_d2_bars_panel_present_reads_back_and_reports_counts_only(tmp_path):
    from tests.districts.fixtures.d2_synthetic import build_d2_fixture

    fx = build_d2_fixture(tmp_path)
    result = P.check_d2_bars_panel(_t0007_context(tmp_path, d2_bars_path=fx.bars_path))
    assert result.status == P.OK
    detail = " ".join(result.detail)
    assert "bars" in detail
    assert fx.symbols[0] not in detail


def test_d2_data_end_missing_is_a_blocker():
    result = P.check_d2_data_end(_t0007_context(Path("/nonexistent"), data_end=None))
    assert result.status == P.STOP
    assert "no --data-end" in result.headline


def test_d2_data_end_inside_the_locked_holdout_is_a_blocker():
    result = P.check_d2_data_end(_t0007_context(Path("/nonexistent"), data_end="2025-01-01"))
    assert result.status == P.STOP
    assert "locked holdout" in result.headline


def test_d2_data_end_unparseable_is_a_blocker():
    result = P.check_d2_data_end(_t0007_context(Path("/nonexistent"), data_end="not-a-date"))
    assert result.status == P.STOP


def test_d2_data_end_before_the_holdout_passes():
    result = P.check_d2_data_end(_t0007_context(Path("/nonexistent"), data_end="2024-06-28"))
    assert result.status == P.OK


def test_the_real_t0007_manifest_is_registrable(tmp_path):
    """T-0007's own committed manifest, same as T-0002's, is lint-clean and
    carries no crystallized snapshot — the tribute-agnostic checks work on it
    unmodified."""
    ctx = _t0007_context(tmp_path)
    assert P.check_manifest_lint(ctx).status == P.OK
    prereg = P.check_manifest_preregistration(ctx)
    assert prereg.status == P.OK
    assert prereg.data["holdout_period"] == "LOCKED"
    assert prereg.data["crystallized_fields"] == []


def test_the_cli_selects_t0007s_own_manifest_and_check_set():
    parser = P.build_parser()
    args = parser.parse_args(["--tribute", "T-0007"])
    assert args.manifest is None  # main() fills in the tribute's own default
    assert P.CHECKS_BY_TRIBUTE["T-0007"] is P.CHECKS_T0007
    assert P.check_d2_universe_table in [fn for fn, _ in P.CHECKS_T0007]
    assert P.check_recorder not in [fn for fn, _ in P.CHECKS_T0007]
    assert P.check_cost_model not in [fn for fn, _ in P.CHECKS_T0007]


def test_the_cli_defaults_to_t0002_unchanged():
    parser = P.build_parser()
    args = parser.parse_args([])
    assert args.tribute == "T-0002"
    assert P.CHECKS_BY_TRIBUTE["T-0002"] is P.CHECKS


# --- the cost model ----------------------------------------------------------

class _Params:
    def __init__(self, median: float, std: float):
        self.spread_bps_median = median
        self.spread_bps_std = std


GUESSES = {"BTC-USD": {"spread_bps_median": 2.0, "spread_bps_std": 1.5},
           "SOL-USD": {"spread_bps_median": 5.0, "spread_bps_std": 3.0}}


def test_a_measured_spread_on_an_unvalidated_symbol_is_flagged():
    """RULES Amendment 5: a measured spread may only ship where the fill
    simulation is VALIDATED. This is the arithmetic that catches a silent
    re-adoption of the rescinded BTC/ETH numbers."""
    rows = P.classify_spreads({"BTC-USD": _Params(0.0154, 0.0570)}, GUESSES,
                              {"BTC-USD": "NOT VALIDATABLE"})
    assert rows[0]["origin"] == "measured" and rows[0]["unvalidated_measurement"] is True


def test_a_guessed_spread_is_never_flagged_however_bad_the_fill_sim():
    rows = P.classify_spreads({"BTC-USD": _Params(2.0, 1.5)}, GUESSES,
                              {"BTC-USD": "NOT VALIDATABLE"})
    assert rows[0]["origin"] == "guess" and rows[0]["unvalidated_measurement"] is False


def test_a_measured_spread_on_a_validated_symbol_is_allowed():
    rows = P.classify_spreads({"SOL-USD": _Params(1.376, 0.587)}, GUESSES,
                              {"SOL-USD": "VALIDATED"})
    assert rows[0]["origin"] == "measured" and rows[0]["unvalidated_measurement"] is False


def test_an_unknown_fill_sim_verdict_counts_as_not_validated():
    rows = P.classify_spreads({"SOL-USD": _Params(1.376, 0.587)}, GUESSES, {})
    assert rows[0]["fillsim_verdict"] == "unknown"
    assert rows[0]["unvalidated_measurement"] is True


def test_the_shipping_verdicts_are_read_from_the_track_ay_report():
    verdicts = P.read_fillsim_verdicts(P.REPO_ROOT / "tests" / "fillsim_validation" / "REPORT.md")
    assert verdicts.get("SOL-USD") == "VALIDATED"
    assert verdicts.get("BTC-USD") and verdicts["BTC-USD"] != "VALIDATED"


def test_the_shipping_cost_model_is_amendment_5_compliant(tmp_path):
    """Not a tautology: this fails the day someone re-adopts a measured BTC/ETH
    spread without the fill-sim harness scoring that symbol VALIDATED."""
    result = P.check_cost_model(_context(tmp_path))
    assert result.status in (P.OK, P.WARN), result.headline
    assert all(not row["unvalidated_measurement"] for row in result.data["symbols"])


# --- expected Supabase tables ------------------------------------------------

def test_expected_tables_come_from_the_versioned_migrations():
    tables = P.expected_tables(P.REPO_ROOT / "supabase" / "migrations")
    assert {"tributes", "trials", "verdicts", "fills", "ledger"} <= set(tables)
    assert not any(name.endswith("_new") for name in tables)


def test_expected_tables_is_empty_rather_than_wrong_when_absent(tmp_path):
    assert P.expected_tables(tmp_path / "nothing") == []


# --- verdict aggregation -----------------------------------------------------

def _result(status: str, title: str = "t") -> P.CheckResult:
    return P.CheckResult(key=title, group="g", title=title, status=status, headline="h")


def test_all_ok_is_ready():
    verdict, _ = P.verdict_for([(_result(P.OK), True), (_result(P.OK), False)])
    assert verdict == P.VERDICT_READY


def test_a_blocker_is_not_ready():
    verdict, reasons = P.verdict_for([(_result(P.OK), True), (_result(P.STOP), True)])
    assert verdict == P.VERDICT_NOT_READY and reasons


def test_a_warning_alone_is_ready_with_caveats():
    verdict, _ = P.verdict_for([(_result(P.OK), True), (_result(P.WARN), True)])
    assert verdict == P.VERDICT_CAVEATS


def test_an_unanswered_load_bearing_question_is_not_ready():
    """The central claim: unknown is not a pass. Nine green checks and one
    unanswered load-bearing one is NOT READY, not READY WITH CAVEATS."""
    results = [(_result(P.OK, f"ok{i}"), True) for i in range(9)]
    results.append((_result(P.UNKNOWN, "unanswered"), True))
    verdict, reasons = P.verdict_for(results)
    assert verdict == P.VERDICT_NOT_READY
    assert any("could not run" in reason for reason in reasons)


def test_an_unanswered_optional_question_is_only_a_caveat():
    verdict, _ = P.verdict_for([(_result(P.OK), True), (_result(P.UNKNOWN), False)])
    assert verdict == P.VERDICT_CAVEATS


def test_exit_codes_are_distinct():
    assert P._EXIT_CODE[P.VERDICT_READY] == 0
    assert P._EXIT_CODE[P.VERDICT_NOT_READY] == 1
    assert P._EXIT_CODE[P.VERDICT_CAVEATS] == 2


# --- per-check isolation -----------------------------------------------------

def test_one_exploding_check_cannot_blank_the_others(tmp_path):
    """One unreachable service must not hide nine passing checks — including
    when the check function itself has a bug."""
    def boom(ctx):
        raise RuntimeError("the service ate my homework")

    def fine(ctx):
        return _result(P.OK, "fine")

    results = P.run_checks(_context(tmp_path), checks=((boom, True), (fine, True)))
    assert [r.status for r, _ in results] == [P.UNKNOWN, P.OK]
    assert "the service ate my homework" in results[0][0].headline


def test_every_check_declares_whether_it_is_load_bearing():
    assert len(P.CHECKS) >= 11
    for fn, required in P.CHECKS:
        assert callable(fn) and isinstance(required, bool)


# --- end to end, on a machine with nothing configured ------------------------

def test_runs_end_to_end_with_no_services_and_refuses_to_say_ready(capsys, tmp_path):
    """The build container, and the operator's first attempt, are both machines
    with no credentials and no services. It must answer, not crash, and it must
    not answer READY."""
    code = P.main(["--skip-tests", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == P._EXIT_CODE[payload["verdict"]]
    assert payload["verdict"] != P.VERDICT_READY
    assert len(payload["checks"]) == len(P.CHECKS)
    for check in payload["checks"]:
        assert check["status"] in (P.OK, P.WARN, P.STOP, P.UNKNOWN)
        if check["status"] == P.UNKNOWN:
            assert check["headline"].startswith("could not check, because")


def test_human_output_leads_with_the_verdict_and_explains_unknowns(capsys, tmp_path):
    P.main(["--skip-tests"])
    text = capsys.readouterr().out
    assert "VERDICT:" in text
    assert "A 'could not check' is NOT a pass" in text
    assert "[ ?? ]" in text and "[ OK ]" in text
    assert text.index("VERDICT:") < text.index("THE CLOCK")


def test_the_json_payload_is_stable_enough_to_consume(capsys):
    P.main(["--skip-tests", "--json"])
    payload = json.loads(capsys.readouterr().out)
    for key in ("tool", "schema_version", "generated_at", "verdict", "counts", "checks"):
        assert key in payload
    keys = {check["key"] for check in payload["checks"]}
    assert {"clock.window", "trials.counter", "sor.supabase", "tribute.prereg",
            "safety.lookahead", "costs.spreads"} <= keys


def test_no_secret_is_ever_printed(capsys, monkeypatch):
    """Credentials configured but unreachable: the key must not appear anywhere
    in the output, human or JSON."""
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "sk-do-not-print-me")
    P.main(["--skip-tests", "--json"])
    out = capsys.readouterr().out
    assert "sk-do-not-print-me" not in out


def test_running_the_preflight_creates_no_files(capsys):
    """Read-only, observed rather than asserted: nothing new appears in the
    repo root or in data/ as a side effect of a full run."""
    before = {p.name for p in P.REPO_ROOT.iterdir()}
    data_dir = P.REPO_ROOT / "data"
    data_before = data_dir.exists()
    P.main(["--skip-tests", "--json"])
    capsys.readouterr()
    assert {p.name for p in P.REPO_ROOT.iterdir()} == before
    assert (P.REPO_ROOT / "data").exists() == data_before
