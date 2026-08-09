from __future__ import annotations

from chronicle.generator import generate, select_kill_list, write
from chronicle.records import build_entries
from tests.chronicle.fixtures import ALL_TRIBUTES, ALL_VERDICTS

ENTRIES = build_entries(ALL_TRIBUTES, ALL_VERDICTS)


def test_select_kill_list_is_additive_over_status():
    selected = select_kill_list(ENTRIES)
    ids = {e.tribute.id for e in selected}
    assert ids == {"T-0002", "T-0003"}


def test_generate_produces_one_page_per_tribute_plus_the_shared_pages():
    files = generate(ENTRIES, n_trials_global=40)
    assert "index.md" in files
    assert "kill_list.md" in files
    assert "sharpe_comparison.md" in files
    for entry in ENTRIES:
        assert f"tributes/{entry.tribute.id}.md" in files


def test_generate_is_pure_and_deterministic():
    files_a = generate(ENTRIES, n_trials_global=40)
    files_b = generate(ENTRIES, n_trials_global=40)
    assert files_a == files_b


def test_write_creates_every_file_on_disk(tmp_path):
    written = write(tmp_path, ENTRIES, n_trials_global=40)
    assert len(written) == len(ENTRIES) + 3
    assert (tmp_path / "index.md").exists()
    assert (tmp_path / "kill_list.md").exists()
    assert (tmp_path / "tributes" / "T-0003.md").exists()
    content = (tmp_path / "tributes" / "T-0003.md").read_text()
    assert "pbo" in content
