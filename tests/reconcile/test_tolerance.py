from decimal import Decimal

import pytest

from reconcile import Tolerance


def test_exact_tolerance_is_zero_with_no_reason():
    tol = Tolerance.exact()
    assert tol.value == Decimal("0")
    assert tol.reason is None


def test_exact_tolerance_requires_exact_equality():
    tol = Tolerance.exact()
    assert tol.matches(Decimal("1.00"), Decimal("1.00"))
    assert not tol.matches(Decimal("1.00"), Decimal("1.0000001"))


def test_nonzero_tolerance_without_reason_rejected():
    with pytest.raises(ValueError, match="documented reason"):
        Tolerance(value=Decimal("0.01"))


def test_nonzero_tolerance_with_blank_reason_rejected():
    with pytest.raises(ValueError, match="documented reason"):
        Tolerance(value=Decimal("0.01"), reason="   ")


def test_nonzero_tolerance_with_reason_is_accepted():
    tol = Tolerance(value=Decimal("0.01"), reason="venue rounds to 1e-2 tick size")
    assert tol.matches(Decimal("1.00"), Decimal("1.01"))
    assert not tol.matches(Decimal("1.00"), Decimal("1.02"))


def test_negative_tolerance_rejected():
    with pytest.raises(ValueError, match=">= 0"):
        Tolerance(value=Decimal("-0.01"), reason="doesn't matter")


def test_tolerance_value_must_be_decimal():
    with pytest.raises(TypeError):
        Tolerance(value=0.01, reason="floats are not exact")


def test_matches_rejects_float_operands():
    tol = Tolerance.exact()
    with pytest.raises(TypeError):
        tol.matches(1.0, 1.0)
