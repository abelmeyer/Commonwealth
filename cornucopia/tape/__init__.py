"""The tape: recorded market data as write-once Parquet in the tape/v1 layout (D-191, D-193).

Modules (imported explicitly; nothing heavy loads with the package, so the
GitHub-hosted ship runner can import ``cornucopia.tape.manifest`` with neither
pandas nor pyarrow installed):

* ``layout``   — path grammar, name validation, each channel's Arrow schema.
* ``manifest`` — the per-day ``_manifest.json``: read, write, merge, day digest.
* ``writer``   — ``TapeWriter``, the drop-in for ``ArcticWriter.write``.
* ``compact``  — closing a day: its hourly parts into one file, verified.
* ``reader``   — ``TapeReader``, the QC/Capitol reader contract over the tape.
* ``gate``     — the droplet side of shipping (``tape-*`` gate actions).
* ``ship``     — the runner side: upload to R2, verify, then prune.
* ``select``   — which store this node uses (``RECORDER_STORE_BACKEND``).
"""
