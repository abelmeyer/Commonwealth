"""app.py smoke test — importorskip on streamlit (requirements-missioncontrol.txt).

Streamlit is not in requirements-core/-dev (D-031 layering: the dashboard is
a standalone package, see requirements-missioncontrol.txt's rationale), so
this test skips on a machine that only installed the core suite and runs for
real on a node that installed the dashboard's own requirements file.
"""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.app import _status_badge  # noqa: E402


def test_status_badge_covers_every_tribute_status():
    from mission_control.data import TRIBUTE_STATUSES

    for status in TRIBUTE_STATUSES:
        assert _status_badge(status) != "•"


def test_status_badge_falls_back_for_unknown_status():
    assert _status_badge("not_a_real_status") == "•"
