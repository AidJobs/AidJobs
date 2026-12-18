"""Crawl finish failure class (T2-06): source vs infrastructure vs refusal.

Infra failures must not increment consecutive_failures or alone auto-pause.
Unknown / unexpected exceptions default to infra (fail closed toward not pausing).
"""
from __future__ import annotations

import re
from typing import Any, Optional

# Word-bounded so "connection refused" (infra) is not treated as employer WAF refusal.
_REFUSAL_RE = re.compile(
    r"\brefused\b|\brefusal\b|challenge|aws\s*waf|\bHTTP\s+202\b|\bHTTP\s+429\b",
    re.IGNORECASE,
)
_SOURCE_MARKERS_RE = re.compile(
    r"empty listing three times|"
    r"unknown source type|"
    r"no parser|"
    r"unsupported source|"
    r"\bHTTP\s+404\b|"
    r"listing gone",
    re.IGNORECASE,
)
# Lock-expiry takeover is a lost run and must still count toward pause (ownership
# contract). Do not treat "Lock expired" as infra — only DB/process blips.
_INFRA_MARKERS_RE = re.compile(
    r"operationalerror|statement timeout|connection refused|"
    r"could not connect|server closed the connection|"
    r"lock timed out|"
    r"Interrupted:.*time limit|process timeout",
    re.IGNORECASE,
)

FAILURE_SOURCE = "source"
FAILURE_INFRA = "infra"
FAILURE_REFUSAL = "refusal"


def classify_failure_class(
    *,
    status: Optional[str] = None,
    message: Optional[str] = None,
    refused: bool = False,
    explicit: Optional[str] = None,
) -> str:
    """Return source | infra | refusal for a finished crawl.

    explicit wins when already set on the result. Refusal (flag or message) next.
    Clear source markers → source. Infra markers or unknown fail → infra.
    """
    if explicit in (FAILURE_SOURCE, FAILURE_INFRA, FAILURE_REFUSAL):
        return explicit
    text = message or ""
    # Infra markers before refusal text so "connection refused" stays infra.
    if _INFRA_MARKERS_RE.search(text):
        return FAILURE_INFRA
    if refused or _REFUSAL_RE.search(text):
        return FAILURE_REFUSAL
    if _SOURCE_MARKERS_RE.search(text):
        return FAILURE_SOURCE
    status_l = (status or "").lower()
    if status_l in ("fail", "failed"):
        # Crawler-reported fails count toward pause unless marked infra (exception
        # paths set explicit=infra). Unknown exceptions must set that explicitly.
        return FAILURE_SOURCE
    return FAILURE_SOURCE


def is_empty_listing(
    *,
    found: Any,
    status: Optional[str] = None,
    message: Optional[str] = None,
) -> bool:
    """True when a successful listing read produced zero jobs (not a fetch failure)."""
    status_l = (status or "").lower()
    if status_l in ("fail", "failed"):
        return False
    try:
        found_n = int(found) if found is not None else None
    except (TypeError, ValueError):
        found_n = None
    if found_n == 0 and status_l in ("ok", "warn", ""):
        return True
    if status_l in ("ok", "warn") and re.search(r"\bNo jobs found\b", message or "", re.I):
        return True
    return False


__all__ = [
    "FAILURE_INFRA",
    "FAILURE_REFUSAL",
    "FAILURE_SOURCE",
    "classify_failure_class",
    "is_empty_listing",
]
