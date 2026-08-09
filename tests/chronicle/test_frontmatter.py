from __future__ import annotations

from chronicle.frontmatter import build_frontmatter


def test_scalars_and_none_render():
    text = build_frontmatter({"id": "T-0001", "n": 3, "note": None})
    lines = text.splitlines()
    assert lines[0] == "---"
    assert lines[-1] == "---"
    assert "id: T-0001" in lines
    assert "n: 3" in lines
    # None is present as an empty value, never the literal string "None".
    assert "note: " in lines
    assert "None" not in text


def test_list_renders_as_block_sequence():
    text = build_frontmatter({"reasons": ["costs_exceed_edge", "wrong_regime"]})
    assert "reasons:\n  - costs_exceed_edge\n  - wrong_regime" in text


def test_empty_list_renders_as_flow_empty():
    text = build_frontmatter({"reasons": []})
    assert "reasons: []" in text


def test_value_with_colon_is_quoted():
    text = build_frontmatter({"note": "ratio: 3:1"})
    assert 'note: "ratio: 3:1"' in text


def test_bool_renders_lowercase():
    text = build_frontmatter({"is_dead": True})
    assert "is_dead: true" in text
