"""Small helpers shared by every SPEC §15 sub-page.

Each numbered page script in this package is a standalone Streamlit entry
point (Streamlit's multipage convention discovers every ``*.py`` directly
under ``mission_control/pages/``), so the handful of things every page needs
— a cached reader, the status badge map — live here once instead of being
copy-pasted four times.

STRICTLY READ-ONLY: :func:`reader` only ever builds a
:class:`mission_control.data.MissionControlReader`, which itself contains no
write-capable Supabase call (enforced by ``test_readonly_guard.py``).
"""
from __future__ import annotations

from typing import Any

import streamlit as st

from mission_control.config import MissionControlConfig
from mission_control.data import MissionControlReader, build_client

STATUS_BADGES = {
    "draft": "📝", "in_arena": "⚔️", "judged": "⚖️", "victor": "🏆",
    "bench": "🪑", "cryo": "🧊", "graveyard": "💀",
}


def status_badge(status: str) -> str:
    return STATUS_BADGES.get(status, "•")


@st.cache_resource
def _client() -> Any:
    return build_client(MissionControlConfig())


@st.cache_resource
def reader() -> MissionControlReader:
    return MissionControlReader(_client())


@st.cache_resource
def local_config() -> MissionControlConfig:
    """Shared config for the file-based sources in ``mission_control.local_sources``.

    Separate from ``reader()``'s Supabase client: bursar and village read
    off disk, not a table, so they need paths, not a client.
    """
    return MissionControlConfig()
