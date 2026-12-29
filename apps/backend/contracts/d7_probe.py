"""Sync wrapper: re-check one apply URL for D-7 shelf-life (outbound + classify_probe).

Used from the daily-pass worker thread (no running event loop). Inconclusive does
not expire or extend.
"""
from __future__ import annotations

import asyncio

import httpcore

from contracts.apply_url_probe import DEFINITIVE_LABELS, classify_probe
from contracts.outbound import FetchError, fetch_url

PROBE_TIMEOUT_S = 12.0
PROBE_TOTAL_TIMEOUT_S = 20.0
# Characters of the fetched page handed to classify_probe. The fetch itself uses the default
# MAX_RESPONSE_BYTES: fetch_url rejects a larger response instead of truncating it.
BODY_BYTES = 8000
# Expected fetch failures. Cancellation and unexpected errors still propagate.
_PROBE_FAILURES = (
    httpcore.TimeoutException,
    httpcore.NetworkError,
    httpcore.ProtocolError,
    TimeoutError,
    OSError,
    ValueError,
)


async def _probe_one_async(url: str) -> str:
    try:
        result = await fetch_url(
            url,
            method="GET",
            headers={"Accept": "text/html,*/*"},
            timeout=PROBE_TIMEOUT_S,
            total_timeout=PROBE_TOTAL_TIMEOUT_S,
        )
        body = (result.text or "")[:BODY_BYTES]
        return classify_probe(int(result.status_code), result.url or url, body)
    except FetchError:
        return "inconclusive"
    except _PROBE_FAILURES:
        return "inconclusive"


def probe_apply_url(url: str) -> str:
    """Return ok / hard_404 / soft_404 / inconclusive. Safe to call from a worker thread."""
    if not url or not str(url).strip():
        return "inconclusive"
    try:
        return asyncio.run(_probe_one_async(str(url).strip()))
    except RuntimeError:
        # Nested event loop (tests): create a fresh loop.
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_probe_one_async(str(url).strip()))
        finally:
            loop.close()


def is_gone(label: str) -> bool:
    return label in DEFINITIVE_LABELS


def is_still_there(label: str) -> bool:
    return label == "ok"
