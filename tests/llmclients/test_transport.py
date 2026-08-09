"""``urllib_transport`` is the one function in this package that ever opens a
socket, and per the track charter no test may call it — every test above
this layer injects a fake. This file only checks the data shape the real
transport and every fake agree on.
"""
from __future__ import annotations

from llmclients.transport import TransportResponse, urllib_transport


def test_transport_response_is_a_plain_status_and_body():
    response = TransportResponse(status=200, body=b'{"ok": true}')
    assert response.status == 200
    assert response.body == b'{"ok": true}'


def test_urllib_transport_is_importable_but_never_invoked_here():
    # Merely proves the real transport exists and is callable-shaped;
    # calling it would make a live network request, which this suite never
    # does (see fakes.py and every other test in tests/llmclients).
    assert callable(urllib_transport)
