"""Building the run's dependencies refuses in words, and never by creating one.

Every test here is a regression. The gauntlet's refusals were written and
tested through the library API — inject a store, inject a registry, assert the
exception — which is exactly the path that never builds either of them. The
production path does, and on 2026-09-12 a rehearsal of the trial-#1 walk found
that all three of its ways to fail did so as a traceback several frames below
anything :mod:`funnel.run` catches:

* ``build_store`` on a machine with no ``arcticdb`` → ``ModuleNotFoundError``,
  raised BEFORE :func:`funnel.assembly.plan` had asked a single question, so
  the refusals that actually matter to an operator — an uncrystallized holdout,
  an unreadable counter — were unreachable on any machine but the recorder node.
* ``build_store`` on a machine WITH ``arcticdb`` and no store → an ``lmdb://``
  URI is not read, it is *created*. ``--dry-run`` promises in its own banner
  that nothing is written. It would have written an empty ArcticDB store.
* ``TrialRegistry()`` with no mlflow → ``ModuleNotFoundError`` out of
  ``cornucopia.trials``, where :mod:`funnel.run` documents a refusal.

The third is the one CLAUDE.md is unconditional about ("if MLflow is down, do
not run experiments — fix MLflow first"), and a traceback is not that sentence.

Nothing here opens a store, reaches a network, or spends anything.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import funnel.assembly as assembly
from funnel.assembly import LazyStore, build_store
from funnel.data import DataUnavailable
from funnel.errors import TrialCounterUnavailable


# ---------------------------------------------------------------------------
# The store is opened at first use, and a dry run never creates one
# ---------------------------------------------------------------------------


def test_build_store_opens_nothing_until_something_reads(tmp_path, monkeypatch):
    """The whole point of the laziness: constructing is free and silent."""
    opened: "list[str]" = []
    monkeypatch.setattr(assembly, "_open_store", lambda uri: opened.append(uri) or object())

    store = build_store(f"lmdb://{tmp_path / 'arctic'}")

    assert isinstance(store, LazyStore)
    assert opened == [], "constructing the store must not open it"


def test_a_missing_lmdb_store_is_refused_rather_than_created(tmp_path):
    """``arcticdb.Arctic('lmdb://…')`` CREATES its directory. So we look first.

    This is the trap D-149 found in ``recorder.json``'s reader and fixed there:
    opening to find out whether a store exists converts "we could not look"
    into "the recorder has never written", and does it by writing.
    """
    missing = tmp_path / "no-store-here"
    store = build_store(f"lmdb://{missing}")

    with pytest.raises(DataUnavailable) as excinfo:
        store.list_feeds("trades")

    assert not missing.exists(), "the refusal must not have created the store"
    assert str(missing) in str(excinfo.value)
    assert "nothing was created" in str(excinfo.value).lower()


def test_the_refusal_names_a_machine_that_can_satisfy_it(tmp_path):
    """An operator reading this needs to know where to go, not just what broke."""
    store = build_store(f"lmdb://{tmp_path / 'absent'}")

    with pytest.raises(DataUnavailable) as excinfo:
        store.list_feeds("trades")

    message = str(excinfo.value)
    assert "droplet" in message, "the recorder node is where the tape is (D-053/D-144)"
    assert "--arctic-uri" in message, "and the flag that points at another one"


def test_an_uninstalled_arcticdb_is_a_refusal_not_an_import_error(tmp_path, monkeypatch):
    """A native dependency missing on this machine is an answer, not a crash."""
    store_dir = tmp_path / "arctic"
    store_dir.mkdir()

    def _raise(uri):
        raise ImportError("No module named 'arcticdb'")

    monkeypatch.setattr(
        "cornucopia.loaders.store.ArcticStore", _raise, raising=True
    )
    store = build_store(f"lmdb://{store_dir}")

    with pytest.raises(DataUnavailable) as excinfo:
        store.read("trades", "KRAKEN", "BTC-USD", None, None)

    assert "arcticdb is not installed" in str(excinfo.value)


def test_a_non_lmdb_uri_is_not_directory_checked(monkeypatch):
    """Only ``lmdb://`` names a directory. An s3/mongo URI is opened and asked."""
    seen: "list[str]" = []

    class _Store:
        def __init__(self, uri):
            seen.append(uri)

        def list_feeds(self, channel):
            return [("KRAKEN", "BTC-USD")]

    monkeypatch.setattr("cornucopia.loaders.store.ArcticStore", _Store, raising=True)

    assert build_store("s3://bucket/store").list_feeds("trades") == [("KRAKEN", "BTC-USD")]
    assert seen == ["s3://bucket/store"]


def test_the_store_is_opened_once_however_many_reads(tmp_path, monkeypatch):
    opens: "list[str]" = []

    class _Store:
        def __init__(self, uri):
            opens.append(uri)

        def list_feeds(self, channel):
            return []

    monkeypatch.setattr("cornucopia.loaders.store.ArcticStore", _Store, raising=True)
    store_dir = tmp_path / "arctic"
    store_dir.mkdir()
    store = build_store(f"lmdb://{store_dir}")

    store.list_feeds("trades")
    store.list_feeds("l2_book")

    assert len(opens) == 1


# ---------------------------------------------------------------------------
# The trial counter refuses in the sentence CLAUDE.md uses
# ---------------------------------------------------------------------------


def test_an_unconstructable_registry_is_a_counter_refusal(monkeypatch):
    """No mlflow on this machine is "the counter is unreachable", in words."""

    def _raise():
        raise ModuleNotFoundError("No module named 'mlflow'")

    monkeypatch.setattr(assembly, "TrialRegistry", _raise)

    with pytest.raises(TrialCounterUnavailable) as excinfo:
        assembly._build_registry()

    message = str(excinfo.value)
    assert "mlflow" in message.lower()
    assert "no trial was spent" in message.lower()
    assert "fix MLflow first" in message, "CLAUDE.md's own instruction, verbatim"


def test_the_counter_refusal_survives_any_construction_failure(monkeypatch):
    """Not just ImportError: a bad tracking URI is the same fact to the funnel."""

    def _raise():
        raise OSError("could not resolve tracking uri")

    monkeypatch.setattr(assembly, "TrialRegistry", _raise)

    with pytest.raises(TrialCounterUnavailable):
        assembly._build_registry()


def test_a_working_registry_is_returned_untouched(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(assembly, "TrialRegistry", lambda: sentinel)

    assert assembly._build_registry() is sentinel
