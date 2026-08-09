"""The mandate loader must reject, never default (SPEC §12, D-030 primitive 1).

Every case here is a mandate file an operator could plausibly produce by
accident — a truncated write, a tab instead of spaces, a commented-out field, a
YAML ``yes`` where a number belongs. The assertion is always the same shape:
the loader **raises**, and the gate built on it therefore denies. Not one of
these may produce a Mandate object with a filled-in default.
"""
from __future__ import annotations

import copy

import pytest

from village.errors import MandateError
from village.mandate import MANDATE_FIELDS, load_mandate

from tests.village.conftest import VALID_MANDATE, write_yaml


def test_a_valid_mandate_loads(tmp_path):
    path = tmp_path / "mandate.yaml"
    write_yaml(path, VALID_MANDATE)

    mandate = load_mandate(path)

    assert mandate.pod_id == VALID_MANDATE["pod_id"]
    assert mandate.instruments == tuple(VALID_MANDATE["instruments"])
    assert mandate.max_order_size == VALID_MANDATE["max_order_size"]
    assert mandate.covers("BTC-USD-PERP")
    assert not mandate.covers("DOGE-USD-PERP")


def test_the_committed_example_is_itself_a_valid_mandate():
    """The example we tell operators to copy must actually load.

    A stale example is how a bad mandate gets written in the first place.
    """
    mandate = load_mandate("village/examples/mandate.example.yaml")
    assert mandate.pod_id == "victor-example"


def test_missing_file_raises(tmp_path):
    with pytest.raises(MandateError) as excinfo:
        load_mandate(tmp_path / "nope.yaml")
    assert "does not exist" in str(excinfo.value)


@pytest.mark.parametrize("field", MANDATE_FIELDS)
def test_every_field_is_required(tmp_path, field):
    """Drop one field at a time. None of them may acquire a default."""
    payload = copy.deepcopy(VALID_MANDATE)
    payload.pop(field)
    path = tmp_path / "mandate.yaml"
    write_yaml(path, payload)

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert field in str(excinfo.value)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("", id="empty_file"),
        pytest.param("   \n\n", id="whitespace_only"),
        pytest.param("just a string", id="scalar_not_mapping"),
        pytest.param("- one\n- two\n", id="list_not_mapping"),
        pytest.param("null\n", id="explicit_null"),
        pytest.param("pod_id: [unclosed\n", id="unparseable_yaml"),
        pytest.param("pod_id: a\n\tinstruments: []\n", id="tab_indentation"),
        pytest.param("{1: 2}\n", id="non_string_keys"),
    ],
)
def test_malformed_files_raise(tmp_path, content):
    path = tmp_path / "mandate.yaml"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(MandateError):
        load_mandate(path)


def test_truncated_mid_write_file_raises(tmp_path):
    """A mandate caught halfway through being written is malformed, not partial."""
    full = "pod_id: victor-test\ninstruments:\n  - BTC-USD-PERP\nmax_order_size: 2.0\n"
    path = tmp_path / "mandate.yaml"
    path.write_text(full[: len(full) // 2], encoding="utf-8")

    with pytest.raises(MandateError):
        load_mandate(path)


def test_unknown_field_raises(tmp_path):
    """An unknown key is usually a typo'd known key — i.e. a limit that is not
    being applied. Rejecting is the only way that typo ever gets noticed."""
    payload = copy.deepcopy(VALID_MANDATE)
    payload["max_order_sze"] = 999999.0
    path = tmp_path / "mandate.yaml"
    write_yaml(path, payload)

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert "unknown field" in str(excinfo.value)


@pytest.mark.parametrize(
    "field",
    ["max_order_size", "max_order_notional", "max_position", "max_gross_notional", "max_net_notional", "max_daily_loss"],
)
@pytest.mark.parametrize(
    "value",
    [
        pytest.param(0, id="zero"),
        pytest.param(-1, id="negative"),
        pytest.param("10", id="numeric_string"),
        pytest.param(True, id="bool_true"),
        pytest.param(None, id="none"),
        pytest.param([1], id="list"),
        pytest.param({"a": 1}, id="mapping"),
        pytest.param(float("nan"), id="nan"),
        pytest.param(float("inf"), id="inf"),
    ],
)
def test_bad_numeric_values_raise(tmp_path, field, value):
    payload = copy.deepcopy(VALID_MANDATE)
    payload[field] = value
    path = tmp_path / "mandate.yaml"
    write_yaml(path, payload)

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert field in str(excinfo.value)


def test_yaml_yes_is_not_a_number(tmp_path):
    """``max_order_size: yes`` parses as ``True``, and ``isinstance(True, int)``
    is ``True`` in Python — so an unguarded loader would read a limit of 1."""
    path = tmp_path / "mandate.yaml"
    path.write_text(
        "\n".join(
            [
                "pod_id: victor-test",
                "instruments: [BTC-USD-PERP]",
                "max_order_size: yes",
                "max_order_notional: 100000",
                "max_position: 10",
                "max_gross_notional: 500000",
                "max_net_notional: 300000",
                "max_daily_loss: 5000",
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert "max_order_size" in str(excinfo.value)


@pytest.mark.parametrize(
    "instruments",
    [
        pytest.param([], id="empty_list"),
        pytest.param("BTC-USD-PERP", id="bare_string"),
        pytest.param(["BTC-USD-PERP", "BTC-USD-PERP"], id="duplicates"),
        pytest.param(["BTC-USD-PERP", ""], id="blank_entry"),
        pytest.param(["BTC-USD-PERP", None], id="null_entry"),
        pytest.param(["BTC-USD-PERP", 42], id="numeric_entry"),
        pytest.param({"BTC-USD-PERP": 1}, id="mapping"),
    ],
)
def test_bad_instrument_universes_raise(tmp_path, instruments):
    payload = copy.deepcopy(VALID_MANDATE)
    payload["instruments"] = instruments
    path = tmp_path / "mandate.yaml"
    write_yaml(path, payload)

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert "instruments" in str(excinfo.value)


@pytest.mark.parametrize(
    "overrides,expected",
    [
        pytest.param({"max_order_size": 20.0}, "max_order_size", id="order_size_above_position"),
        pytest.param({"max_net_notional": 900000.0}, "max_net_notional", id="net_above_gross"),
        pytest.param(
            {"max_order_notional": 900000.0}, "max_order_notional", id="order_notional_above_gross"
        ),
    ],
)
def test_internally_incoherent_mandates_raise(tmp_path, overrides, expected):
    """Each field is individually fine; together they describe a boundary that
    cannot be honoured. The gate must never be where that first shows up."""
    payload = copy.deepcopy(VALID_MANDATE)
    payload.update(overrides)
    path = tmp_path / "mandate.yaml"
    write_yaml(path, payload)

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert expected in str(excinfo.value)


def test_all_errors_are_reported_not_just_the_first(tmp_path):
    payload = copy.deepcopy(VALID_MANDATE)
    payload["max_order_size"] = -1
    payload["max_position"] = -1
    payload["instruments"] = []
    path = tmp_path / "mandate.yaml"
    write_yaml(path, payload)

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert len(excinfo.value.errors) >= 3


def test_python_object_payload_is_not_executed(tmp_path):
    """A limits file must never be able to construct a Python object.

    ``yaml.load`` with the default loader would run this. ``safe_load`` refuses,
    and the refusal must surface as a rejected mandate, not as a crash.
    """
    path = tmp_path / "mandate.yaml"
    path.write_text(
        "pod_id: !!python/object/apply:os.system ['touch /tmp/village-pwned']\n",
        encoding="utf-8",
    )

    with pytest.raises(MandateError):
        load_mandate(path)


def test_oversized_file_is_rejected_before_parsing(tmp_path):
    """A YAML alias bomb expands during parse, so the guard has to be the byte
    cap in front of the parser, not anything the parser could tell us."""
    path = tmp_path / "mandate.yaml"
    path.write_text("pod_id: " + "x" * (64 * 1024 + 1), encoding="utf-8")

    with pytest.raises(MandateError) as excinfo:
        load_mandate(path)
    assert "cap" in str(excinfo.value)


def test_directory_in_place_of_file_raises(tmp_path):
    directory = tmp_path / "mandate.yaml"
    directory.mkdir()

    with pytest.raises(MandateError):
        load_mandate(directory)


def test_non_utf8_file_raises(tmp_path):
    path = tmp_path / "mandate.yaml"
    path.write_bytes(b"pod_id: \xff\xfe\x00bad\n")

    with pytest.raises(MandateError):
        load_mandate(path)
