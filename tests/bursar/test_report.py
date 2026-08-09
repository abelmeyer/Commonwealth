from pathlib import Path

from bursar.report import mission_control_summary


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_mission_control_summary_shape(tmp_path):
    _write(
        tmp_path / "2026-06.md",
        "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
        "| 2026-06-01 | llm_api | 150 | a |\n",
    )
    _write(
        tmp_path / "2026-07.md",
        "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
        "| 2026-07-01 | llm_api | 150 | b |\n"
        "| 2026-07-02 | bad_category | 5 | broken |\n",
    )
    _write(
        tmp_path / "2026-08.md",
        "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
        "| 2026-08-01 | llm_api | est. 150 | c |\n"
        "| 2026-08-02 | infra | 6 | d |\n",
    )

    summary = mission_control_summary(tmp_path)

    row_keys = {(r["month"], r["category"]) for r in summary["rows"]}
    assert row_keys == {
        ("2026-06", "llm_api"),
        ("2026-07", "llm_api"),
        ("2026-08", "llm_api"),
        ("2026-08", "infra"),
    }

    aug_llm = next(
        r for r in summary["rows"] if r["month"] == "2026-08" and r["category"] == "llm_api"
    )
    assert aug_llm["total_usd"] == "150"
    assert aug_llm["has_estimate"] is True

    gate = summary["gate"]
    assert gate["latest_month"] == "2026-08"
    assert gate["monthly_run_rate_usd"] == "150"
    assert gate["threshold_usd"] == "100"
    assert gate["consecutive_months_over_threshold"] == 3
    assert gate["gate_tripped"] is True

    assert len(summary["errors"]) == 1
    assert summary["errors"][0]["reason"].startswith("unknown category")


def test_mission_control_summary_with_no_ledger_files(tmp_path):
    summary = mission_control_summary(tmp_path)
    assert summary["rows"] == []
    assert summary["errors"] == []
    assert summary["gate"]["gate_tripped"] is False
    assert summary["gate"]["latest_month"] is None


def test_mission_control_summary_on_real_ledger_directory_does_not_crash():
    summary = mission_control_summary(Path(__file__).resolve().parents[2] / "ledger")
    assert isinstance(summary["rows"], list)
    assert isinstance(summary["errors"], list)
    assert "gate_tripped" in summary["gate"]
