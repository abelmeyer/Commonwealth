"""Shared strategies and helpers for the property suite.

Not a test module (no ``test_`` prefix, so pytest never collects it) and it
imports hypothesis at the top level — every module that imports it has already
run ``pytest.importorskip("hypothesis")``.

The strategies here are deliberately *hostile*. A property test whose generator
only produces well-formed values proves the happy path over and over; the useful
question is what a package does with a NaN quantity, a bare ``None`` where an
order was expected, or a 900-character instrument name. Where a strategy is
meant to be well-formed it says so in its name (``valid_orders``), and where it
is meant to be junk it says that too (``junk_numbers``).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from hypothesis import strategies as st

from village.orders import ProposedOrder

# ---------------------------------------------------------------- identifiers

#: Printable ASCII, which is what an order id / pod id / symbol actually is.
PRINTABLE = st.characters(min_codepoint=33, max_codepoint=126)


def identifiers(min_size: int = 1, max_size: int = 12):
    """Non-empty printable identifiers."""
    return st.text(alphabet=PRINTABLE, min_size=min_size, max_size=max_size)


def junk_strings():
    """Strings a caller might supply where an identifier was expected.

    Includes the three shapes that get past a naive ``if not value`` check or a
    naive length check: whitespace-only, empty, and over the gate's 256-char cap.
    """
    return st.one_of(
        st.just(""),
        st.just("   "),
        st.just("\t\n"),
        st.text(max_size=8),
        st.text(alphabet="x", min_size=257, max_size=300),
    )


def junk_numbers():
    """Values that are not a usable positive finite quantity.

    NaN is the one worth naming: every comparison against NaN is False, so
    ``quantity > max_order_size`` is False for a NaN quantity and a limit check
    written the obvious way *passes* it.
    """
    return st.one_of(
        st.just(float("nan")),
        st.just(float("inf")),
        st.just(float("-inf")),
        st.just(0.0),
        st.just(-0.0),
        st.floats(min_value=-1e6, max_value=0, allow_nan=False, allow_infinity=False),
        st.just(True),  # bool is an int subclass; the gate rejects it explicitly
        st.just(None),
        st.text(max_size=4),
    )


def positive_numbers(max_value: float = 1e6):
    return st.floats(
        min_value=1e-9,
        max_value=max_value,
        allow_nan=False,
        allow_infinity=False,
        allow_subnormal=False,
    )


# --------------------------------------------------------------- village gate

POD = "pod-property"
INSTRUMENT = "BTC-USD-PERP"
OTHER_INSTRUMENT = "ETH-USD-PERP"
NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)

#: A mandate whose fields are all distinct numbers, so a test that asserts
#: "the binding cap was the mandate's" cannot pass by coincidence.
MANDATE = {
    "pod_id": POD,
    "instruments": [INSTRUMENT, OTHER_INSTRUMENT],
    "max_order_size": 2.0,
    "max_order_notional": 100_000.0,
    "max_position": 10.0,
    "max_gross_notional": 500_000.0,
    "max_net_notional": 300_000.0,
    "max_daily_loss": 5_000.0,
}

RISK_LIMITS = {
    "max_order_notional": 150_000.0,
    "max_position_notional": 400_000.0,
    "max_gross_notional": 600_000.0,
    "max_net_notional": 400_000.0,
    "max_daily_loss": 20_000.0,
    "max_snapshot_age_seconds": 30.0,
}

#: The book every gate property starts from: one long, marked, small loss today.
SNAPSHOT_POSITIONS = {INSTRUMENT: 1.0}
SNAPSHOT_MARKS = {INSTRUMENT: 50_000.0}
SNAPSHOT_PNL = -100.0

#: An order comfortably inside every limit above — the example every
#: "denies everything" property must include, or it could pass vacuously.
CANONICAL_ORDER = ProposedOrder(
    order_id="ord-canonical",
    pod_id=POD,
    instrument=INSTRUMENT,
    side="buy",
    quantity=1.0,
    limit_price=50_000.0,
)


def valid_orders():
    """Orders that are well formed. Not necessarily inside the limits."""
    return st.builds(
        ProposedOrder,
        order_id=identifiers(),
        pod_id=st.sampled_from([POD, "other-pod"]),
        instrument=st.sampled_from([INSTRUMENT, OTHER_INSTRUMENT, "DOGE-USD-PERP"]),
        side=st.sampled_from(["buy", "sell"]),
        quantity=positive_numbers(max_value=20.0),
        limit_price=positive_numbers(max_value=200_000.0),
    )


def in_limit_orders():
    """Orders inside every mandate and risk limit, given the fixture book.

    Sizing is derived from the constants above rather than hard-coded, so a
    limit changed in one place cannot leave this strategy silently generating
    orders that should be denied.
    """
    max_qty = min(
        MANDATE["max_order_size"],
        MANDATE["max_position"] - abs(SNAPSHOT_POSITIONS[INSTRUMENT]),
    )
    return st.builds(
        ProposedOrder,
        order_id=identifiers(),
        pod_id=st.just(POD),
        instrument=st.just(INSTRUMENT),
        side=st.just("buy"),
        quantity=st.floats(
            min_value=0.001,
            max_value=max_qty,
            allow_nan=False,
            allow_infinity=False,
        ),
        limit_price=st.floats(
            min_value=1.0,
            max_value=SNAPSHOT_MARKS[INSTRUMENT],
            allow_nan=False,
            allow_infinity=False,
        ),
    )


def arbitrary_orders():
    """``ProposedOrder`` with any field possibly junk — well formed or not."""
    return st.builds(
        ProposedOrder,
        order_id=st.one_of(identifiers(), junk_strings(), st.none(), st.integers()),
        pod_id=st.one_of(st.sampled_from([POD, "other"]), junk_strings(), st.none()),
        instrument=st.one_of(
            st.sampled_from([INSTRUMENT, OTHER_INSTRUMENT]), junk_strings(), st.none()
        ),
        side=st.one_of(st.sampled_from(["buy", "sell"]), st.text(max_size=5), st.none()),
        quantity=st.one_of(positive_numbers(max_value=20.0), junk_numbers()),
        limit_price=st.one_of(positive_numbers(max_value=200_000.0), junk_numbers()),
    )


def non_orders():
    """Things that are not a ``ProposedOrder`` at all.

    A gate is not entitled to assume its caller passed the right type: an
    execution shell with a bug hands it a dict, and the answer must still be a
    recorded DENY rather than a ``TypeError`` somebody's ``except`` swallows.
    """
    return st.one_of(
        st.none(),
        st.integers(),
        st.text(max_size=6),
        st.dictionaries(st.text(max_size=3), st.integers(), max_size=3),
        st.lists(st.integers(), max_size=3),
    )


def order_like():
    """Anything the gate might be handed: valid, malformed, or not an order."""
    return st.one_of(valid_orders(), arbitrary_orders(), non_orders())


def is_wellformed(order) -> bool:
    """Independent re-derivation of ``village.gate._check_order_wellformed``.

    Written from the module's *docstring and rules*, not by calling it — a
    property that asserts a function agrees with itself asserts nothing. If this
    and the gate ever disagree, one of the two is wrong and the test says so.
    """
    if not isinstance(order, ProposedOrder):
        return False
    for field_name in ("order_id", "pod_id", "instrument"):
        value = getattr(order, field_name)
        if not isinstance(value, str) or not value.strip():
            return False
        if len(value) > 256:
            return False
    if order.side not in ("buy", "sell"):
        return False
    for field_name in ("quantity", "limit_price"):
        value = getattr(order, field_name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if not math.isfinite(float(value)) or float(value) <= 0:
            return False
    return True
