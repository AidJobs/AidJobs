"""Classify live Apply-URL probe results (report only; never expires).

Labels match scripts/check_apply_links.py --probe and the admin Apply-link
probe. Soft-404 / closed-banner expiry stays under contract section 6
(separate decision).
"""
from __future__ import annotations

SOFT_404_MARKERS = (
    "job not found",
    "position not found",
    "has been filled",
    "no longer available",
    "this job is closed",
    "this posting has expired",
    "error=true",
    "sorry, we can't find",
    "page not found",
    "invalid url",
)

PROBE_LABELS = frozenset({"ok", "hard_404", "soft_404", "inconclusive"})
DEFINITIVE_LABELS = frozenset({"hard_404", "soft_404"})


def classify_probe(status: int | None, final_url: str, body: str) -> str:
    """Return one of ok / hard_404 / soft_404 / inconclusive."""
    lower_url = (final_url or "").lower()
    lower_body = (body or "")[:8000].lower()
    if status == 404:
        return "hard_404"
    if "error=true" in lower_url or "invalidurl" in lower_url.replace("-", ""):
        return "hard_404"
    if status in (202, 403, 405, 429) or status is None:
        return "inconclusive"
    if status >= 500:
        return "inconclusive"
    if any(marker in lower_body for marker in SOFT_404_MARKERS):
        return "soft_404"
    if status is not None and 200 <= status < 400:
        return "ok"
    return "inconclusive"