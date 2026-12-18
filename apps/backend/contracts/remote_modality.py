"""Central work-modality detector (Package R / R-hybrid / T2-09).

One detector for persist, title-facts, backfill, and the D-18 score harness.
Detects **home-based**, **remote**, and **hybrid** (home-based is never dropped
when hybrid is added).

Public Work style remains one bucket (any of the three) via ``is_remote``.
Canonical arrangement is written separately as ``work_modality``:
``remote`` | ``hybrid`` | ``onsite`` | ``unknown`` (precision-first for remote,
aligned with W-59 ``isConfirmedFullyRemote`` intent).

Sets ``is_remote`` True when any modality kind is present; never clears True→False.

Hardship geography, negated remote, choice titles (``City or Remote``), and
employer **benefits boilerplate** are excluded — precision over recall.
"""
from __future__ import annotations

import re
from typing import Any, FrozenSet, Iterable, Literal, MutableMapping, Optional

# Strip tags before scanning free-text bodies (descriptions often arrive as HTML).
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")

Kind = str  # "home_based" | "remote" | "hybrid"
WorkModality = Literal["remote", "hybrid", "onsite", "unknown"]

# Geography / sensing senses of "remote" — not work modality.
_HARDSHIP_TAIL = (
    r"(?:area|areas|location|locations|community|communities|village|villages|"
    r"district|districts|region|regions|province|provinces|island|islands|"
    r"settlement|settlements|part(?:s)?\s+of\s+the\s+country|field(?:\s+site)?s?|"
    r"sensing|monitoring)\b"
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
    r"model|office|schedule))?\b|"
    r"\bremote\s*/\s*hybrid\b|"
    r"\bhybrid\s*/\s*remote\b|"
    r"\bhybrid\s+within\b",
    re.IGNORECASE,
)

_REMOTE = re.compile(
    r"\bremoto\b|\bremotely\b|"
    r"\b(?:fully\s+)?remote(?:\s+(?:work(?:ing)?|role|position|post|job|consultancy|"
    r"assignment|basis|only|positions|roles|jobs))?\b(?!\s+" + _HARDSHIP_TAIL + r")",
    re.IGNORECASE,
)

# Expanded toward W-59 NOT_FULLY_REMOTE_SIGNS (involve; fully remote positions/roles).
_NEGATED_REMOTE = re.compile(
    r"\b(?:(?:is|are|was|were)\s+)?not\s+(?:a\s+)?(?:fully\s+)?"
    r"remote(?:\s+(?:work(?:ing)?|role|position|post|job|basis|only|positions|roles|jobs))?\b|"
    r"\b(?:no|non[- ]|without)\s+(?:fully\s+)?remote\s+work\b|"
    r"\bremote\s+work\s+(?:is\s+)?(?:not\s+)?"
    r"(?:available|permitted|allowed|offered|possible)\b|"
    r"\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include|involve)\s+"
    r"(?:any\s+)?(?:fully\s+)?remote(?:\s+or\s+hybrid)?"
    r"(?:\s+(?:work(?:ing)?(?:\s+arrangements?)?|positions?|roles?|jobs?))?\b|"
    r"\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include|involve)"
    r"[^.\n]{0,60}\bremote(?:\s+or\s+hybrid)?(?:\s+work(?:ing)?)?\b|"
    r"\b(?:cannot|can'?t|unable\s+to)\s+work\s+remotely\b|"
    r"\b(?:this\s+)?(?:role|position|post|job)\s+is\s+not\s+remote\b|"
    r"\bnot\s+eligible\s+for\s+(?:fully\s+)?remote\b|"
    r"\bnot\s+hybrid\b|"
    r"\bremote\b[^.\n]{0,30}\b(?:is|are)\s+not\b|"
    r"\b(?:fully\s+)?remote\s+(?:positions?|roles?|jobs?)\s+"
    r"(?:are\s+)?(?:not\s+)?(?:available|offered|permitted)\b",
    re.IGNORECASE,
)

# Title / place only: "NYC or Remote", "Remote or Washington" — not fully remote.
_OR_REMOTE_CHOICE = re.compile(
    r"\b\w[\w\s,./&-]{0,40}\bor\s+remote\b|"
    r"\bremote\s+or\s+\w",
    re.IGNORECASE,
)

_EXPLICIT_FULLY_REMOTE = re.compile(
    r"\b(?:fully|100\s?%|entirely|completely)[\s-]+remote\b",
    re.IGNORECASE,
)

_REMOTE_IN_PLACE_OR_TITLE = re.compile(
    r"\bremote\b(?!\s+" + _HARDSHIP_TAIL + r")",
    re.IGNORECASE,
)

# Signs that rule out a precision-first fully-remote label (W-59 spirit).
_NOT_FULLY_REMOTE = re.compile(
    r"\bhybrid\b|"
    r"\bon[- ]?site\b|"
    r"\bin[- ]office\b|"
    r"\b(?:in|at)\s+the\s+office\b|"
    r"\boffice[- ]based\b|"
    r"\bin[- ]person\b|"
    r"\b(?:not|no|non|without)[\s-]+(?:a\s+)?(?:fully[\s-]+)?remote\b|"
    r"\bnot\s+(?:\w+\s+){0,3}(?:fully\s+)?remote\b|"
    r"\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include|involve)"
    r"[^.\n]{0,60}\bremote\b|"
    r"\bremote\s+(?:work(?:ing)?\s+)?(?:is\s+|are\s+)?(?:not|isn'?t|aren'?t|unavailable)\b|"
    r"\b(?:isn'?t|aren'?t|cannot|can'?t|unable\s+to)\s+(?:\w+\s+){0,3}remote(?:ly)?\b|"
    r"\b(?:partial(?:ly)?|partly|occasional(?:ly)?|some|limited|flexible)\s+remote\b|"
    r"\bremote\s+(?:work(?:ing)?\s+)?(?:may|might|is\s+(?:limited|occasional|possible|eligible))\b|"
    r"\bremote[- ]eligible\b|"
    r"\bup\s+to\s+\d+\s?%\s+remote\b|"
    r"\b(?:one|two|three|four|1|2|3|4)\s+days?\s+(?:a|per|each|every)\s+week\b|"
    r"\b(?:in|at|to|from|visit)\s+(?:our|the)\s+(?:\w+\s+){0,2}offices?\b(?!\s+of\b)|"
    r"\b(?:based\s+(?:at|in)|visits?(?:\s+to)?|travel(?:l?ing)?\s+to|meet\s+at)\s+"
    r"(?:(?:our|the)\s+)?(?:\w+\s+){0,2}(?:headquarters|hq)\b|"
    r"\b(?:in|at|to)\s+the\s+workplace\b|"
    r"\bwithin\s+\w+\s+(?:miles?|mi|km|kilomet(?:er|re)s)\b|"
    r"\bremote\b[^.\n]{0,30}\b(?:is|are)\s+not\b|"
    r"\bremote\b[^.\n]{0,40}\b(?:negotiable|(?:up)?on\s+request)\b|"
    r"\b(?:negotiable|(?:up)?on\s+request)\b[^.\n]{0,40}\bremote\b|"
    r"\bcommut(?:e|ing)\b|"
    r"\b(?:must|required\s+to|need\s+to|willing\s+to|able\s+to)\s+relocate\b|"
    r"\boffice\s+\d+\s+days?\b|"
    r"\b\d+\s*[-–]\s*\d+\s+days?\s+(?:a|per|each|every)\s+week\s+(?:in|at)\s+"
    r"(?:the\s+)?office\b",
    re.IGNORECASE,
)

_ONSITE = re.compile(
    r"\bon[- ]?site\b|"
    r"\bin[- ]office\b|"
    r"\bin[- ]person\b|"
    r"\boffice[- ]based\b|"
    r"\b(?:in|at)\s+the\s+office\b|"
    r"\b(?:based\s+)?(?:at|in|from)\s+(?:our|the)\s+(?:\w+\s+){0,2}"
    r"(?:office|offices|headquarters|hq)\b(?!\s+of\b)|"
    r"\bwork(?:s|ing)?\s+from\s+(?:our|the)\s+(?:\w+\s+){0,2}offices?\b(?!\s+of\b)|"
    r"\bmust\s+be\s+(?:based|located|present)\s+(?:on[- ]?site|in[- ]office|in[- ]person)\b",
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


def _join_places(
    location: Optional[str],
    places: Optional[Iterable[Optional[str]]],
) -> str:
    bits: list[str] = []
    if location:
        bits.append(plain_text(location))
    if places is not None:
        for part in places:
            text = plain_text(part if isinstance(part, str) else (str(part) if part else None))
            if text:
                bits.append(text)
    return " | ".join(b for b in bits if b)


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


_STRONG_ANTI_REMOTE = re.compile(
    r"\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include|involve)"
    r"[^.\n]{0,60}\bremote\b|"
    r"\b(?:is|are|was|were)\s+not\s+(?:a\s+)?(?:fully\s+)?remote\b|"
    r"\bnot\s+eligible\s+for\s+(?:fully\s+)?remote\b|"
    r"\bremote\s+(?:work(?:ing)?\s+)?(?:is\s+|are\s+)?(?:not|isn'?t|aren'?t|unavailable)\b|"
    r"\b(?:isn'?t|aren'?t|cannot|can'?t|unable\s+to)\s+(?:\w+\s+){0,3}remote(?:ly)?\b|"
    r"\bremote\b[^.\n]{0,30}\b(?:is|are)\s+not\b|"
    r"\b(?:fully\s+)?remote\s+(?:positions?|roles?|jobs?)\s+"
    r"(?:are\s+)?(?:not\s+)?(?:available|offered|permitted)\b|"
    r"\b(?:partial(?:ly)?|partly|occasional(?:ly)?)\s+remote\b|"
    r"\bremote[- ]eligible\b|"
    r"\bup\s+to\s+\d+\s?%\s+remote\b|"
    r"\bremote\b[^.\n]{0,40}\b(?:negotiable|(?:up)?on\s+request)\b|"
    r"\b(?:negotiable|(?:up)?on\s+request)\b[^.\n]{0,40}\bremote\b",
    re.IGNORECASE,
)


def _has_hybrid_signal(text: str) -> bool:
    """Hybrid / office-days / remote+office mix (after negation strip)."""
    prepared = _prepare(text)
    if _HYBRID.search(prepared):
        return True
    # Office-days schedules (with or without "per week").
    if re.search(
        r"\b(?:one|two|three|four|1|2|3|4)(?:\s*[-–]\s*(?:one|two|three|four|1|2|3|4))?"
        r"\s+days?\s+"
        r"(?:(?:a|per|each|every)\s+week\b|(?:minimum\s+)?(?:in|at)\s+(?:the\s+)?office\b)",
        prepared,
        re.IGNORECASE,
    ):
        return True
    if re.search(
        r"\b(?:one|two|three|four|1|2|3|4)\s+days?\s+(?:a|per|each|every)\s+week\b",
        prepared,
        re.IGNORECASE,
    ) and re.search(r"\b(?:office|in[- ]person|on[- ]?site)\b", prepared, re.IGNORECASE):
        return True
    if re.search(
        r"\bremote\b[^.\n]{0,40}\b(?:and|&|/)\s+(?:office|in[- ]person|on[- ]?site)\b|"
        r"\b(?:office|in[- ]person|on[- ]?site)\b[^.\n]{0,40}\b(?:and|&|/)\s+remote\b",
        prepared,
        re.IGNORECASE,
    ):
        return True
    return False


def classify_work_modality(
    title: Optional[str] = None,
    description: Optional[str] = None,
    *,
    location: Optional[str] = None,
    places: Optional[Iterable[Optional[str]]] = None,
) -> WorkModality:
    """Canonical arrangement token for ``jobs.work_modality`` (D-18 / T2-09).

    Priority (first match wins; precision over recall for ``remote``):

    1. Negation / exclusion against remote → ``onsite`` when office cues, else ``unknown``
    2. Hybrid / office-days → ``hybrid``
    3. ``X or Remote`` choice in title/place → ``unknown`` (or ``hybrid`` if hybrid also)
    4. Fully remote / home-based arrangement → ``remote``
    5. On-site cues → ``onsite``
    6. Else → ``unknown``
    """
    title_text = plain_text(title)
    place_text = _join_places(location, places)
    body = plain_text(description)
    place_or_title = " | ".join(p for p in (title_text, place_text) if p)
    all_text = " | ".join(p for p in (place_or_title, body) if p)

    if not all_text:
        return "unknown"

    has_hybrid = _has_hybrid_signal(all_text)
    strong_negation = bool(_NEGATED_REMOTE.search(all_text) or _STRONG_ANTI_REMOTE.search(all_text))

    # 1) Negation / exclusion — do not call the role fully remote.
    if strong_negation and not has_hybrid:
        return "onsite" if _ONSITE.search(all_text) else "unknown"

    # 2) Hybrid
    if has_hybrid:
        return "hybrid"

    # 3) Choice place/title ("X or Remote") — not fully remote.
    if place_or_title and _OR_REMOTE_CHOICE.search(place_or_title):
        return "unknown"

    # 4) Fully remote (precision-first, W-59 spirit).
    says_remote_place = bool(
        place_or_title and _REMOTE_IN_PLACE_OR_TITLE.search(place_or_title)
    )
    says_explicit = bool(body and _EXPLICIT_FULLY_REMOTE.search(body))
    says_home = bool(_HOME_BASED.search(_prepare(all_text)))
    if (says_remote_place or says_explicit or says_home) and not _NOT_FULLY_REMOTE.search(
        all_text
    ):
        return "remote"

    # 5) On-site without remote/hybrid arrangement
    if _ONSITE.search(all_text) and not text_says_remote_modality(
        title_text, place_text, body
    ):
        return "onsite"

    return "unknown"


def apply_remote_modality(candidate: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """OR ``is_remote=True`` when any modality kind is found; never write False.

    Also writes ``work_modality`` when title / place / description text is present
    (overwrite from classifier; leave the key unset when there is no text so a
    stored value is not cleared on a silent empty recrawl).
    """
    location_bits: list[Any] = [
        candidate.get("location_raw"),
        candidate.get("location"),
    ]
    locations = candidate.get("locations")
    if isinstance(locations, (list, tuple)):
        location_bits.extend(x for x in locations if x)
    elif isinstance(locations, str):
        location_bits.append(locations)

    title = candidate.get("title")
    description = candidate.get("description")
    snippet = candidate.get("description_snippet")
    body = description if plain_text(description) else snippet

    texts = [title, body, *location_bits]
    if any(plain_text(p if isinstance(p, str) else (str(p) if p else None)) for p in texts):
        candidate["work_modality"] = classify_work_modality(
            title,
            body,
            location=candidate.get("location_raw") or candidate.get("location"),
            places=location_bits,
        )

    if candidate.get("is_remote") is True:
        return candidate
    if text_says_remote_modality(
        title,
        *location_bits,
        description,
        snippet,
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
