"""The default path: a real export of this repo with no credentials.

This is the central claim of the whole track — that the Capitol is complete,
honest and non-broken from the zero-credential, zero-verdict machine it will
actually first run on, while the evidence views carry real content from
committed artifacts. Every assertion here is about that claim.
"""
from __future__ import annotations

import json

from capitol.export.runner import SNAPSHOT_NAMES

FILE_FED_LIVE_TODAY = ("tributes", "fillsim", "safeguards", "spend", "registry", "arena_map", "meta")
SUPABASE_FED = ("verdicts", "trials")


def _document(export, name):
    return json.loads((export.out_dir / f"{name}.json").read_text(encoding="utf-8"))


def test_every_declared_file_is_written(real_export):
    written = sorted(path.name for path in real_export.paths)
    assert written == sorted(f"{name}.json" for name in SNAPSHOT_NAMES)


def test_every_file_carries_full_provenance(real_export):
    for path in real_export.paths:
        provenance = json.loads(path.read_text(encoding="utf-8"))["provenance"]
        assert provenance["generated_at_utc"] == real_export.generated_at_utc
        assert provenance["source"].strip()
        assert "git_sha" in provenance and "git_dirty" in provenance
        assert provenance["status"] in ("live", "empty", "unavailable")


def test_every_non_live_file_says_why(real_export):
    for snapshot in real_export.snapshots:
        if snapshot.status != "live":
            assert snapshot.note and snapshot.note.strip(), (
                f"{snapshot.filename} is {snapshot.status} with no explanation — a silent "
                "empty state is exactly what CONTRACT rule 3 forbids"
            )


def test_supabase_fed_snapshots_are_unavailable_not_empty(real_export):
    """Without credentials we did not look. Saying "empty" would claim we did."""
    for name in SUPABASE_FED:
        provenance = _document(real_export, name)["provenance"]
        assert provenance["status"] == "unavailable", f"{name}.json"
        assert "not looked at" in provenance["note"]


def test_no_unavailable_file_reports_a_measurement(real_export):
    """The general form of the trials rule, re-checked on the emitted BYTES.

    ``Snapshot.__post_init__`` enforces this at construction; this reads the
    files back, so a future builder that bypasses the constructor still trips.
    """
    for path in real_export.paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        if document["provenance"]["status"] != "unavailable":
            continue
        assert _measurements(document["data"]) == [], (
            f"{path.name} reports {_measurements(document['data'])} it never measured"
        )


def _measurements(value, path="data"):
    found = []
    if isinstance(value, bool) or isinstance(value, (int, float)):
        found.append(path)
    elif isinstance(value, dict):
        for key, sub in value.items():
            found.extend(_measurements(sub, f"{path}.{key}"))
    elif isinstance(value, list) and value:
        found.append(path)
    return found


def test_trials_never_reports_a_zero_counter(real_export):
    """The single most consequential fabrication this exporter could commit.

    SPEC §3's trial counter is what every deflated statistic is deflated by; a
    dashboard reading zero trials off an unreachable mirror would understate
    the multiple-testing burden of the entire tournament.
    """
    document = _document(real_export, "trials")
    assert document["provenance"]["status"] == "unavailable"
    assert "global_n" not in document["data"]
    assert document["data"]["counter_of_record"] == "MLflow"


def test_file_fed_snapshots_carry_real_content(real_export):
    for name in FILE_FED_LIVE_TODAY:
        document = _document(real_export, name)
        assert document["provenance"]["status"] == "live", f"{name}.json on a bare checkout"
        assert document["data"], f"{name}.json is live but carries no data"


def test_tributes_reproduce_the_mechanism_paragraph_verbatim(real_export, repo_root):
    """CONTRACT: "VERBATIM, never truncated in the snapshot". SPEC §7 makes the
    mechanism the entry condition, and the Tribute Card is where a reader checks
    the condition was actually met."""
    cards = _document(real_export, "tributes")["data"]["tributes"]
    assert cards, "the repo has committed manifests; the snapshot found none"
    for card in cards:
        source = (repo_root / card["manifest_path"]).read_text(encoding="utf-8")
        assert card["mechanism"], f"{card['id']} has no mechanism paragraph"
        # The YAML folded scalar re-wraps lines; compare on collapsed whitespace.
        assert " ".join(card["mechanism"].split()) in " ".join(source.split())


def test_tributes_carry_their_pre_committed_kill_criteria(real_export):
    """The kill criteria are the promise the Prosecutor is later held to; a
    card that silently lost one would let a death be argued after the fact."""
    for card in _document(real_export, "tributes")["data"]["tributes"]:
        assert isinstance(card["kill_criteria"], dict)
        assert card["kill_criteria"], f"{card['id']} shows no kill criteria"


def test_safeguards_report_the_register_rather_than_deciding_it(real_export, repo_root):
    """The board's content is the red-team report's own words. If someone edits
    docs/redteam-report.md, the board changes — and only then."""
    findings = _document(real_export, "safeguards")["data"]["findings"]
    register = (repo_root / "docs" / "redteam-report.md").read_text(encoding="utf-8")
    assert findings, "the register lists findings; the board shows none"
    for finding in findings:
        assert finding["status"] in ("open", "closed")
        if finding["status"] == "closed":
            assert "closed" in finding["severity"].lower() or finding.get("closed_by")
        assert finding["title"][:40] in register


def test_safeguards_never_claim_a_suite_passed(real_export):
    """An inventory, never a result: a JSON file asserting a green goes stale
    the moment someone breaks the suite, and a stale green is worse than no
    green (docs/visual-layer.md). The exporter has no network by design."""
    suites = _document(real_export, "safeguards")["data"]["suites"]
    assert suites, "the lookahead suite exists; the board lists no suites"
    for suite in suites:
        assert suite["status"] == "unknown"
        assert "CI" in suite["source"]


def test_fillsim_carries_the_committed_report_numbers(real_export):
    data = _document(real_export, "fillsim")["data"]
    symbols = {row["symbol"]: row for row in data["symbols"]}
    assert symbols["BTC-USD"]["verdict"] == "NOT VALIDATABLE"
    assert symbols["SOL-USD"]["verdict"] == "VALIDATED"
    assert symbols["BTC-USD"]["median_optimism_bps"] == 4.708
    assert symbols["BTC-USD"]["sweeps"] == 677 and isinstance(symbols["BTC-USD"]["sweeps"], int)
    assert data["root_cause"]


def test_spend_reports_the_gate_without_recomputing_it(real_export):
    """``bursar`` decides the D-012 gate on Decimals; the exporter carries its
    verdict as a boolean, so the float conversion for display can never move
    the gate."""
    data = _document(real_export, "spend")["data"]
    assert data["months"], "the Ledger has entries; the snapshot shows no months"
    assert isinstance(data["gate_tripped"], bool)
    assert data["malformed_lines"] == []
    for month in data["months"]:
        assert month["total_usd"] == round(sum(month["by_category"].values()), 6)


def test_calibration_is_live_where_measurable_and_honest_where_not(real_export):
    """Reading the committed parquet fixtures needs pyarrow, which CI does not
    install. Either state is acceptable; collapsing to an empty trail is not."""
    document = _document(real_export, "calibration")
    if document["provenance"]["status"] == "live":
        symbols = {s["symbol"] for s in document["data"]["symbols"]}
        assert {"BTC-USD", "ETH-USD", "SOL-USD"} <= symbols
        for symbol in document["data"]["symbols"]:
            assert symbol["fields"], f"{symbol['symbol']} has no decision trail"
            for field in symbol["fields"]:
                assert field["reason"], f"{field['field']} has a status with no reason"
    else:
        assert document["provenance"]["status"] == "unavailable"
        assert document["data"]["symbols"] == []
        note = document["provenance"]["note"]
        assert "pyarrow" in note or "fixtures" in note


def test_cornucopia_is_unavailable_without_a_qc_directory(real_export, repo_root):
    """data/qc/ is written by the recorder node and is gitignored. On any other
    machine the honest answer is "no reports here", never "the feeds are clean"."""
    document = _document(real_export, "cornucopia")
    if (repo_root / "data" / "qc").is_dir():
        assert document["provenance"]["status"] in ("live", "empty")
    else:
        assert document["provenance"]["status"] == "unavailable"
        assert "NOT 'the feeds are clean'" in document["provenance"]["note"]


def test_meta_indexes_every_file_and_omits_the_rows_it_cannot_count(real_export):
    meta = _document(real_export, "meta")["data"]
    indexed = {entry["name"]: entry for entry in meta["files"]}
    assert set(indexed) == set(SNAPSHOT_NAMES)
    for snapshot in real_export.snapshots:
        entry = indexed[snapshot.name]
        assert entry["status"] == snapshot.status
        if snapshot.status == "unavailable":
            assert "rows" not in entry, f"{snapshot.name}: a row count we never took"
            assert entry["note"]


def test_the_continuity_clock_is_absent_rather_than_false(real_export):
    """"We cannot see the recorder" and "the recorder has not managed 72 clean
    hours" are different facts; ``accepted: false`` would state the second."""
    clock = _document(real_export, "meta")["data"]["clock"]
    if _document(real_export, "cornucopia")["provenance"]["status"] != "live":
        assert clock == {}, "a clock derived from a source we could not read"


def test_cli_exits_zero_and_writes_every_file(tmp_path, empty_world, capsys):
    """``python -m capitol.export`` is the operator's whole interface. It must
    exit 0 on a machine with no credentials and no sources at all — an alarming
    exit code for the normal state trains the operator to ignore the one that
    matters. Pointed at a bare directory so this stays fast and free of the
    ~20 s calibration measurement the fixture-backed export already covers.
    """
    from capitol.export.__main__ import main

    out = tmp_path / "snapshots"
    code = main(["--offline", "--repo-root", str(empty_world), "--out", str(out)])
    captured = capsys.readouterr().out

    assert code == 0
    assert "capitol export" in captured
    for name in SNAPSHOT_NAMES:
        assert f"{name}.json" in captured
        assert (out / f"{name}.json").is_file()
    assert "unavailable=" in captured


def test_cli_defaults_to_the_checkout_it_lives_in():
    """The default repo root is resolved from the module, not the working
    directory, so the operator can run the export from anywhere."""
    from capitol.export.__main__ import _REPO_ROOT

    assert (_REPO_ROOT / "capitol" / "export" / "__main__.py").is_file()
    assert (_REPO_ROOT / "capitol" / "CONTRACT.md").is_file()


def test_the_registry_carries_the_slate_verbatim(real_export, repo_root):
    """RULES.md is the pre-registration; the snapshot must quote it, not retell it."""
    data = _document(real_export, "registry")["data"]
    rules = (repo_root / "RULES.md").read_text(encoding="utf-8")
    ids = [h["id"] for h in data["hypotheses"]]
    assert ids[:9] == [f"H{i}" for i in range(1, 10)], ids
    assert "H11" in ids and "H12" in ids
    for hypothesis in data["hypotheses"]:
        assert hypothesis["mechanism"] in rules, hypothesis["id"]
        assert hypothesis["predicted_sign"] in rules, hypothesis["id"]
    by_id = {h["id"]: h for h in data["hypotheses"]}
    assert by_id["H1"]["added_by"] == "original slate"
    assert by_id["H10"]["added_by"] == "Amendment 1"
    assert by_id["H11"]["added_by"] == "Amendment 6"
    assert by_id["H11"]["registered"] == "2026-09-06"
    assert [a["number"] for a in data["amendments"]] == [1, 2, 3, 4, 5, 6, 7]  # Amendment 7 (D-179)
    assert [h["district"][:2] for h in data["holdout"]] == ["D1", "D2", "D3"]
    assert data["registered_at"] == "2026-07-21"


def test_the_spend_snapshot_lists_the_rows_it_counted(real_export):
    """Every line item shown on the Ledger page is a row the totals include."""
    data = _document(real_export, "spend")["data"]
    assert data["lines"], "the Ledger has rows; the snapshot lists none"
    counted = round(sum(sum(m["by_category"].values()) for m in data["months"]), 6)
    listed = round(sum(line["amount_usd"] for line in data["lines"]), 6)
    assert counted == listed
    dates = [line["date"] for line in data["lines"]]
    assert dates == sorted(dates, reverse=True), "newest first"
    vps = [s for s in data["subscriptions"] if s["name"].startswith("VPS")]
    assert vps and vps[0]["amount_usd"] == 6.0 and vps[0]["status"] == "ON"
