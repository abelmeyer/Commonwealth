"""The registration ceremony as a command (``python -m intake.register``).

What is tested here is mostly about REFUSAL and about telling the truth: this
command spends nothing by itself, but it is the doorway to spending a trial,
and a doorway that silently half-works is worse than one that is locked.
"""
from __future__ import annotations

import pandas as pd
import pytest

from holdout import MANIFEST_KEY, crystallize
from intake import register as cli
from tests.intake.manifest_fixtures import manifest_dict, write_manifest

REGISTERED = pd.Timestamp("2026-08-12 04:55:00", tz="UTC")


def test_a_rejected_manifest_registers_nothing_and_exits_nonzero(tmp_path, capsys):
    bad = manifest_dict(district="D1")
    bad["mechanism"] = "too short"
    path = write_manifest(tmp_path, bad)

    code = cli.main([str(path)])

    assert code == 2
    assert "REJECTED at intake" in capsys.readouterr().err


def test_dry_run_writes_nothing_and_needs_no_credentials(tmp_path, capsys, monkeypatch):
    """The operator must be able to see what registration would do from a
    machine with no credentials at all — otherwise the only way to find out is
    to do it."""
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_KEY", raising=False)
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    before = path.read_text(encoding="utf-8")

    code = cli.main([str(path), "--dry-run"])

    out = capsys.readouterr().out
    assert code == 0
    assert "DRY RUN" in out
    assert path.read_text(encoding="utf-8") == before


def test_missing_credentials_refuse_loudly_rather_than_half_registering(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setattr(cli, "build_client", _raise_credentials)
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    before = path.read_text(encoding="utf-8")

    code = cli.main([str(path)])

    assert code == 3
    assert "NOT REGISTERED" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == before, "a refused run must not touch the file"


def test_an_existing_snapshot_is_announced_before_it_is_replaced(tmp_path, capsys):
    """Re-registering a tribute that was already registered MOVES its holdout
    boundary. That is sometimes legitimate and always significant, so the
    command says it out loud instead of doing it quietly."""
    existing = crystallize("D1", REGISTERED).to_snapshot()
    path = write_manifest(tmp_path, manifest_dict(district="D1", **{MANIFEST_KEY: existing}))

    cli.main([str(path), "--dry-run"])

    out = capsys.readouterr().out
    assert "already carries a crystallized holdout snapshot" in out
    assert "REPLACES it" in out


def test_there_is_no_flag_for_choosing_your_own_registration_instant():
    """A ``--registered-at`` flag would be a knob for choosing one's own
    holdout boundary, which is precisely what RULES §1 forbids. Pinned as a
    test because the omission is deliberate and would otherwise look like an
    oversight to the next person adding a convenience flag."""
    parser_actions = cli.main.__doc__ or ""
    with pytest.raises(SystemExit):
        cli.main(["whatever.md", "--registered-at", "2020-01-01"])
    assert "registered-at" not in parser_actions


def _raise_credentials(*_args, **_kwargs):
    from intake.config import CredentialsNotConfigured

    raise CredentialsNotConfigured("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
