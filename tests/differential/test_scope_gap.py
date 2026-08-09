"""Scope gap, recorded loudly rather than left silent (D-095, Track W).

The Track W charter names four statistics to differential-test: Sharpe,
Sortino, max drawdown, and annualized volatility. As of this writing,
``gamemaker/`` implements exactly ONE of the four: ``sharpe_ratio``
(``gamemaker/deflation.py``, differential-tested in ``test_sharpe_ratio.py``).

Grepping ``gamemaker/*.py`` for Sortino, drawdown, or an annualized-volatility
computation turns up nothing — the package's four statistics are purged K-fold
CV, the Deflated Sharpe Ratio (which uses the plain per-period Sharpe above),
PBO via CSCV, and the parameter-plateau check. None of those is a Sortino
ratio, a max-drawdown calculation, or a standalone annualized-volatility
statistic.

A worker session for this track owns ONLY ``tests/differential/`` and a
requirements file — it may not add the missing statistics to ``gamemaker/``
(that would be an uninvited change to a directory this track does not own,
and Sharpe/Sortino/drawdown/volatility choices belong with whichever
DECISIONS-authorized session designs the Gamemaker's return-based diagnostics).

These three tests exist so the gap is a visible, named SKIP in test output —
not silence that reads as "differential-tested and fine". Each documents
exactly what an eventual implementation should be checked against, and what
convention questions D-095's adoption of empyrical implies it will need to
answer (ddof, annualization period, and — for Sortino specifically — the
downside-deviation target return).

If one of these three lands in gamemaker/ in a future session, the fix here
is to delete the matching skip and write the real differential test next to
test_sharpe_ratio.py, following the same pattern: agreement under matched
conventions, explicit tests for any intentional divergence.
"""
from __future__ import annotations

import pytest

import gamemaker

pytest.importorskip(
    "empyrical", reason="empyrical is a dev-only oracle (D-095); pip install -r requirements-differential.txt"
)


def test_sortino_ratio_not_yet_implemented() -> None:
    """No gamemaker.sortino_ratio (or equivalent) exists to differential-test.

    empyrical.sortino_ratio(returns, required_return=0, annualization=1) is
    the oracle to check against once one lands. Convention question to settle
    then: our required_return (MAR) default, and whether downside deviation
    uses ddof=0 (empyrical's default) or ddof=1 (matching sharpe_ratio's
    convention here) — that choice needs its own DECISIONS entry, not a
    silent pick.
    """
    assert not hasattr(gamemaker, "sortino_ratio")
    pytest.skip("gamemaker has no Sortino ratio implementation yet — nothing to differential-test")


def test_max_drawdown_not_yet_implemented() -> None:
    """No gamemaker.max_drawdown (or equivalent) exists to differential-test.

    empyrical.max_drawdown(returns) is the oracle to check against once one
    lands. Convention question to settle then: empyrical computes drawdown on
    a synthetic cumulative-return index starting at 100 (compounded, not
    additive) — our implementation needs to either match that compounding
    convention or document why it diverges (e.g. an additive/log-return
    equity curve, which is common in cost-stack-adjusted P&L).
    """
    assert not hasattr(gamemaker, "max_drawdown")
    pytest.skip("gamemaker has no max-drawdown implementation yet — nothing to differential-test")


def test_annualized_volatility_not_yet_implemented() -> None:
    """No gamemaker.annual_volatility (or equivalent) exists to differential-test.

    empyrical.annual_volatility(returns, annualization=...) is the oracle to
    check against once one lands. Convention question to settle then: sample
    std uses ddof=1 in empyrical (matching sharpe_ratio's convention here),
    but the annualization factor must match whatever periodicity the returns
    series actually is (daily/hourly/per-trade) — passing empyrical's default
    'daily' (252) against a non-daily series would silently misstate risk.
    """
    assert not hasattr(gamemaker, "annual_volatility")
    pytest.skip("gamemaker has no annualized-volatility implementation yet — nothing to differential-test")
