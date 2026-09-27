"""D-192: the droplet gate's tape-list/tape-stream/qc-log actions.

Mirrors tests/tools/test_home_gate.py's style: run the real gate script as a
subprocess with a crafted SSH_ORIGINAL_COMMAND, and check what it refuses
before it ever reaches python. COMMONWEALTH_REPO/COMMONWEALTH_PY let a test
point the script at a throwaway checkout instead of /opt/commonwealth (D-192
made both overridable for exactly this; the droplet itself never sets
either, so production is unaffected).
"""
import json
import pathlib
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
GATE = REPO_ROOT / "ops" / "actions-gate.sh"
DROPLET_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "droplet.yml"


def run_gate(command: str, *, repo=None, py=None, env_extra=None):
    env = {"PATH": "/usr/bin:/bin", "COMMONWEALTH_REPO": str(repo or REPO_ROOT)}
    if py is not None:
        env["COMMONWEALTH_PY"] = str(py)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        ["bash", str(GATE)],
        input="", capture_output=True, text=True,
        env={**env, "SSH_ORIGINAL_COMMAND": command},
    )


def test_unknown_action_still_refused():
    r = run_gate("rm-everything")
    assert r.returncode == 64
    assert "REFUSED" in r.stdout


def test_refused_help_line_mentions_new_actions():
    r = run_gate("bogus")
    assert "tape-list" in r.stdout
    assert "tape-stream" in r.stdout
    assert "qc-log" in r.stdout


def test_tape_list_takes_no_argument(tmp_path):
    # Falls through the fake python before reaching it, since $py doesn't
    # exist under tmp_path — that's fine, it proves the argument shape was
    # accepted and we got past validation without needing a real python.
    fake_py = tmp_path / "python"
    fake_py.write_text("#!/bin/sh\necho called with: \"$@\"\n")
    fake_py.chmod(0o755)
    r = run_gate("tape-list", py=fake_py)
    assert r.returncode == 0
    assert "called with:" in r.stdout


def test_tape_list_with_argument_refused():
    r = run_gate("tape-list something")
    assert r.returncode == 64
    assert "REFUSED" in r.stdout
    assert "takes no argument" in r.stdout


def test_tape_stream_missing_all_args_refused():
    r = run_gate("tape-stream")
    assert r.returncode == 64
    assert "needs exactly 3 words" in r.stdout


def test_tape_stream_wrong_arg_count_refused():
    r = run_gate("tape-stream trades kraken.BTC-USD")
    assert r.returncode == 64
    assert "needs exactly 3 words" in r.stdout

    r = run_gate("tape-stream trades kraken.BTC-USD 2025-07-05 extra-word")
    assert r.returncode == 64
    assert "needs exactly 3 words" in r.stdout


def test_tape_stream_unknown_channel_refused():
    r = run_gate("tape-stream not_a_real_channel kraken.BTC-USD 2025-07-05")
    assert r.returncode == 64
    assert "unknown or disallowed channel" in r.stdout


def test_tape_stream_book_l2_explicitly_refused():
    r = run_gate("tape-stream book_l2 kraken.BTC-USD 2025-07-05")
    assert r.returncode == 64
    assert "book_l2" in r.stdout
    assert "never streamed" in r.stdout


def test_tape_stream_bad_date_formats_refused():
    for bad_date in ["2025-7-5", "07-05-2025", "2025/07/05", "today", "2025-07-051", ""]:
        r = run_gate(f"tape-stream trades kraken.BTC-USD {bad_date}".rstrip())
        assert r.returncode == 64, f"date {bad_date!r} should have been refused"
        assert "REFUSED" in r.stdout


def test_tape_stream_every_allowed_channel_accepted(tmp_path):
    fake_py = tmp_path / "python"
    fake_py.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
    fake_py.chmod(0o755)
    for channel in ["trades", "funding", "open_interest", "kalshi_book", "kalshi_trades", "kalshi_resolutions"]:
        r = run_gate(f"tape-stream {channel} some.symbol 2025-07-05", py=fake_py)
        assert r.returncode == 0, r.stdout + r.stderr
        argv = r.stdout.strip().splitlines()
        assert argv == [
            "tools/stream_window.py", "--channel", channel,
            "--symbol", "some.symbol", "--date", "2025-07-05",
        ]


def test_tape_stream_injection_attempts_pass_through_as_literal_argv(tmp_path):
    """A symbol carrying shell metacharacters must never be interpreted as shell syntax.

    Each payload is a SINGLE word (no internal whitespace) so it fills
    exactly the symbol slot rather than being split into extra words by the
    gate's own `set -- $arg` — that word-splitting is on IFS whitespace only,
    never on `;`, `|`, `&`, `$()` or backticks, and there is no `eval` or
    `sh -c "...$tsymbol..."` anywhere between the SSH_ORIGINAL_COMMAND env
    var and the final quoted argv to python, so none of these characters is
    ever re-parsed as shell syntax. The fake 'python' echoes its argv back
    (proving the payload arrived byte-for-byte) and would print ALREADY-PWNED
    if a canary file it does not itself create had somehow appeared first.
    """
    canary = tmp_path / "pwned"
    fake_py = tmp_path / "python"
    fake_py.write_text(
        "#!/bin/sh\n"
        f"[ -f {canary} ] && echo ALREADY-PWNED\n"
        "printf 'ARGV<%s>\\n' \"$@\"\n"
    )
    fake_py.chmod(0o755)

    payloads = [
        "kraken.BTC-USD;touch",
        "$(touch)",
        "`touch`",
        "kraken.BTC-USD|touch",
        "kraken.BTC-USD&&touch",
        "kraken.BTC-USD'quoted'",
        'kraken.BTC-USD"double"',
        "../../etc/passwd",
    ]
    for payload in payloads:
        r = run_gate(f"tape-stream trades {payload} 2025-07-05", py=fake_py)
        assert not canary.exists(), f"canary created for payload {payload!r}"
        assert "ALREADY-PWNED" not in r.stdout
        assert r.returncode == 0, f"payload {payload!r} unexpectedly refused: {r.stdout}{r.stderr}"
        assert f"ARGV<{payload}>" in r.stdout, (payload, r.stdout)


def test_tape_stream_glob_metacharacter_channel_does_not_bypass_allowlist():
    for payload in ["*", "?", "[a-z]*", "trades|kalshi_book"]:
        r = run_gate(f"tape-stream {payload} kraken.BTC-USD 2025-07-05")
        assert r.returncode == 64, f"channel {payload!r} should have been refused"
        assert "unknown or disallowed channel" in r.stdout


def test_qc_log_default_and_argument():
    # journalctl for a nonexistent unit in this sandbox: either it prints
    # nothing useful or errors, but must not be REFUSED, and must not crash
    # the script under `set -e`.
    r = run_gate("qc-log")
    assert r.returncode == 0
    r = run_gate("qc-log 500")
    assert r.returncode == 0
    r = run_gate("qc-log 5001")
    assert r.returncode == 64
    assert "at most 1000 lines" in r.stdout
    r = run_gate("qc-log not-a-number")
    assert r.returncode == 64
    assert "REFUSED" in r.stdout


def test_no_shell_or_eval_added():
    src = GATE.read_text()
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    assert "eval" not in code
    assert ".env" not in code
    assert "restart commonwealth-recorder" not in code


def test_workflow_tape_options_present():
    wf = DROPLET_WORKFLOW.read_text()
    assert "tape-list" in wf
    assert "tape-stream" in wf
    assert "qc-log" in wf
