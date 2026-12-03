"""Central remote / home-based work-modality detector (Package R).

One detector for persist (every crawl save), title-facts parity, and backfill.
Sets ``is_remote`` to True only when evidence is clear; never clears True → False.

Hardship / geography prose ("remote area", "remote communities", remote sensing)
is not modality. Prefer a miss over marking an office job remote.
"""
from __future__ import annotations

import re
from typing import Any, MutableMapping, Optional

# Strip tags before scanning free-text bodies (descriptions often arrive as HTML).
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")

# Geography / sensing senses of "remote" — not work modality.
_HARDSHIP_TAIL = (
    r"(?:area|areas|location|locations|community|communities|village|villages|"
    r"district|districts|region|regions|province|provinces|island|islands|"
    r"settlement|settlements|part(?:s)?\s+of\s+the\s+country|field(?:\s+site)?s?|"
    r"sensing)\b"
)

# Clear modality cues in title, location, or full JD.
_MODALITY = re.compile(
    r"home[- ]based|work(?:ing)?\s+from\s+home|\bwfh\b|"
    r"t[eé]l[eé]travail|telework\w*|telecommut\w*|\bremoto\b|"
    r"\bremotely\b|"
    r"\b(?:fully\s+)?remote(?:\s+(?:work(?:ing)?|role|position|post|job|consultancy|"
    r"assignment|basis|only))?\b(?!\s+" + _HARDSHIP_TAIL + r")",
    re.IGNORECASE,
)

# Office / on-site statements that would otherwise match bare "remote".
# Masked out before modality search (precision over recall).
_NEGATED_REMOTE = re.compile(
    r"\b(?:(?:is|are|was|were)\s+)?not\s+(?:a\s+)?(?:fully\s+)?"
    r"remote(?:\s+(?:work(?:ing)?|role|position|post|job|basis|only))?\b|"
    r"\b(?:no|non[- ]|without)\s+(?:fully\s+)?remote\s+work\b|"
    r"\bremote\s+work\s+(?:is\s+)?(?:not\s+)?"
    r"(?:available|permitted|allowed|offered|possible)\b|"
    r"\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include)\s+"
    r"(?:any\s+)?(?:fully\s+)?remote\s+work(?:ing)?(?:\s+arrangements?)?\b|"
    r"\b(?:cannot|can'?t|unable\s+to)\s+work\s+remotely\b|"
    r"\b(?:this\s+)?(?:role|position|post|job)\s+is\s+not\s+remote\b",
    re.IGNORECASE,
)


def plain_text(value: Optional[str]) -> str:
    """HTML-ish to plain text for modality scanning."""
    if not value:
        return ""
    text = _TAG.sub(" ", str(value))
    return _WS.sub(" ", text).strip()


def text_says_remote_modality(*parts: Optional[str]) -> bool:
    """True when any part clearly indicates remote or home-based work."""
    for part in parts:
        text = plain_text(part)
        if not text:
            continue
        text = _NEGATED_REMOTE.sub(" ", text)
        if _MODALITY.search(text):
            return True
    return False


def apply_remote_modality(candidate: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """OR ``is_remote=True`` onto a save candidate when title/location/full JD say so.

    Never writes False. If evidence is missing, drops a non-True ``is_remote`` key
    so upsert cannot clear a stored True on a silent re-crawl (same idea as
    listing-only ``page_not_read``).
    """
    if candidate.get("is_remote") is True:
        return candidate
    location_bits = [
        candidate.get("location_raw"),
        candidate.get("location"),
    ]
    locations = candidate.get("locations")
    if isinstance(locations, (list, tuple)):
        location_bits.extend(str(x) for x in locations if x)
    elif isinstance(locations, str):
        location_bits.append(locations)
    if text_says_remote_modality(
        candidate.get("title"),
        *location_bits,
        candidate.get("description"),
        candidate.get("description_snippet"),
    ):
        candidate["is_remote"] = True
    else:
        candidate.pop("is_remote", None)
    return candidate


def remote_from_texts(
    title: Optional[str] = None,
    description: Optional[str] = None,
    *,
    location: Optional[str] = None,
) -> bool:
    """Facts-path helper: modality from title and/or full description (+ optional location)."""
    return text_says_remote_modality(title, location, description)
