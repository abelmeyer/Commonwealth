"""D-190: the home-node gate refuses anything off its allowlist and never grows an irreversible act."""
import pathlib, re, subprocess

GATE = pathlib.Path(__file__).resolve().parents[2] / "ops" / "home-gate.sh"
WF = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "home.yml"


def test_unknown_action_refused(tmp_path):
    r = subprocess.run(["bash", str(GATE), "rm-everything"], capture_output=True, text=True,
                       env={"COMMONWEALTH_REPO": str(pathlib.Path(__file__).resolve().parents[2]),
                            "HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})
    assert r.returncode == 64 and "refused" in r.stdout


def test_no_irreversible_acts():
    src = GATE.read_text()
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    for line in code.splitlines():
        if "intake.register" in line or "funnel.run" in line:
            assert "--dry-run" in line, line
    assert ".env" not in code and "eval" not in code and "rm -" not in code


def test_workflow_options_match_gate():
    opts = set(re.findall(r"^\s+- ([a-z0-9-]+)$", WF.read_text(), re.M))
    cases = set(re.findall(r"^\s{2}([a-z0-9-]+)\)", GATE.read_text(), re.M))
    assert opts == cases
