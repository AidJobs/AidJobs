"""Central work-modality detector (Package R / R-hybrid).

One detector for persist, title-facts, and backfill. Detects **home-based**,
**remote**, and **hybrid** (home-based is never dropped when hybrid is added).

Public Work style is one bucket (any of the three). Chips use a specific label.
Sets ``is_remote`` True when any modality kind is present; never clears True→False.

Hardship geography, negated remote, and employer **benefits boilerplate**
("Flexible working: Remote and hybrid…") are excluded — precision over recall.
"""
from __future__ import annotations

import re
from typing import Any, FrozenSet, MutableMapping, Optional

# Strip tags before scanning free-text bodies (descriptions often arrive as HTML).
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")

Kind = str  # "home_based" | "remote" | "hybrid"

# Geography / sensing senses of "remote" — not work modality.
_HARDSHIP_TAIL = (
    r"(?:area|areas|location|locations|community|communities|village|villages|"
    r"district|districts|region|regions|province|provinces|island|islands|"
    r"settlement|settlements|part(?:s)?\s+of\s+the\s+country|field(?:\s+site)?s?|"
    r"sensing)\b"
)

# Benefits / perks lines that list remote/hybrid as an option, not the role modality.
_BOILERPLATE = re.compile(
    r"flexible\s+working\s*:\s*[^.\n]{0,120}|"
    r"what\s+(?:we|you'll|you\s+will)\s+get\s*:[^\n]{0,200}|"
    r"benefits?(?:\s+include|\s*:)?[^\n]{0,200}?remote[^\n]{0,80}|"
    r"connecting\s+remotely\s+from\s+your\s+home|"
    r"option\s+to\s+work\s+remotely\s+on\s+occasion|"
    r"occasional(?:ly)?\s+remote\s+work(?:ing)?\s+(?:is\s+)?(?:possible|available)",
    re.IGNORECASE,
)

_HOME_BASED = re.compile(
    r"home[- ]based|work(?:ing)?\s+from\s+home|\bwfh\b|"
    r"t[eé]l[eé]travail|telework\w*|telecommut\w*",
    re.IGNORECASE,
)

_HYBRID = re.compile(
    r"\bhybrid(?:\s+(?:work(?:ing)?|role|position|post|job|arrangement|basis|"
    r"model|office))?\b|"
    r"\bremote\s*/\s*hybrid\b|"
    r"\bhybrid\s*/\s*remote\b",
    re.IGNORECASE,
)

_REMOTE = re.compile(
    r"\bremoto\b|\bremotely\b|"
    r"\b(?:fully\s+)?remote(?:\s+(?:work(?:ing)?|role|position|post|job|consultancy|"
    r"assignment|basis|only))?\b(?!\s+" + _HARDSHIP_TAIL + r")",
    re.IGNORECASE,
)

_NEGATED_REMOTE = re.compile(
    r"\b(?:(?:is|are|was|were)\s+)?not\s+(?:a\s+)?(?:fully\s+)?"
    r"remote(?:\s+(?:work(?:ing)?|role|position|post|job|basis|only))?\b|"
    r"\b(?:no|non[- ]|without)\s+(?:fully\s+)?remote\s+work\b|"
    r"\bremote\s+work\s+(?:is\s+)?(?:not\s+)?"
    r"(?:available|permitted|allowed|offered|possible)\b|"
    r"\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include)\s+"
    r"(?:any\s+)?(?:fully\s+)?remote\s+work(?:ing)?(?:\s+arrangements?)?\b|"
    r"\b(?:cannot|can'?t|unable\s+to)\s+work\s+remotely\b|"
    r"\b(?:this\s+)?(?:role|position|post|job)\s+is\s+not\s+remote\b|"
    r"\bnot\s+hybrid\b",
    re.IGNORECASE,
)

_CHIP_ORDER = (
    ("remote", "Remote"),
    ("home_based", "Home-based"),
    ("hybrid", "Hybrid"),
)


def plain_text(value: Optional[str]) -> str:
    """HTML-ish to plain text for modality scanning."""
    if not value:
        return ""
    text = _TAG.sub(" ", str(value))
    return _WS.sub(" ", text).strip()


def _prepare(text: str) -> str:
    text = _BOILERPLATE.sub(" ", text)
    text = _NEGATED_REMOTE.sub(" ", text)
    return text


def classify_work_modality_kinds(*parts: Optional[str]) -> FrozenSet[Kind]:
    """Return the set of modality kinds found (home_based, remote, hybrid)."""
    kinds: set[str] = set()
    for part in parts:
        text = plain_text(part)
        if not text:
            continue
        text = _prepare(text)
        if _HOME_BASED.search(text):
            kinds.add("home_based")
        if _HYBRID.search(text):
            kinds.add("hybrid")
        if _REMOTE.search(text):
            kinds.add("remote")
    return frozenset(kinds)


def modality_chip_label(kinds: FrozenSet[Kind]) -> Optional[str]:
    """Honest chip label; home-based kept as its own word when present."""
    labels = [lab for key, lab in _CHIP_ORDER if key in kinds]
    return " / ".join(labels) if labels else None


def text_says_remote_modality(*parts: Optional[str]) -> bool:
    """True when home-based, remote, or hybrid modality is indicated."""
    return bool(classify_work_modality_kinds(*parts))


def apply_remote_modality(candidate: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """OR ``is_remote=True`` when any modality kind is found; never write False."""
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
    """Facts-path helper: any modality from title and/or full description."""
    return text_says_remote_modality(title, location, description)


def modality_from_texts(
    title: Optional[str] = None,
    description: Optional[str] = None,
    *,
    location: Optional[str] = None,
) -> Optional[str]:
    """Chip label from title / location / full description."""
    return modality_chip_label(classify_work_modality_kinds(title, location, description))
