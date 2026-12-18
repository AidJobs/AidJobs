"""
Title facts worked out when read (W-42; growth plan decision 14; UX-08 item 11).

Fixed lists in code with tests. Nothing is stored on job rows. Sectors come from
the Package 2 merge of the job sector classifier and the organisation-focus
library (browse sectors + provenance). Title function rules remain for the
legacy ``functions`` field; classifier roles ship as ``roles``. A capped
description prefix may fill only high-precision gaps (grade, contract,
duration, open-to). Remote/home-based uses the shared Package R detector over
the full description (contracts.remote_modality).
"""
from __future__ import annotations

import re
from typing import Any, Optional

from app.sector_facts import merge_sector_facts
from contracts.advert_language import (
    detect_advert_language,
    map_advert_language,  # noqa: F401 — re-export
)
from contracts.deadline_text import is_rolling_deadline
from contracts.remote_modality import (
    classify_work_modality,
    modality_from_texts,
    remote_from_texts,
)
from core.browse_sectors import BROWSE_SECTORS

# Cap applied in SQL as left(description, N) when the cache is rebuilt (PR2).
DESCRIPTION_PREFIX_LIMIT = 500
# Contract coverage: labeled / appointment cues may read deeper than the prefix.
DESCRIPTION_CONTRACT_SCAN_LIMIT = 12000

# Curly apostrophe, matching apps/frontend/lib/site/facts.ts.
_APOS = "\u2019"

CONTRACTS = (
    "Consultancy",
    "Fixed term",
    "Temporary",
    "Internship",
    "Fellowship",
)
OPEN_TO = ("International", "Nationals")
LANGUAGES = (
    "English",
    "French",
    "Spanish",
    "Portuguese",
    "Arabic",
    "Swahili",
    "Amharic",
    "German",
)
LEVELS = (
    "Entry",
    "Mid-career",
    "Senior",
    "Leadership",
    "Support staff",
)

SDG: dict[int, dict[str, Any]] = {
    1: {"goal": 1, "name": "No poverty", "colour": "#E5243B"},
    2: {"goal": 2, "name": "Zero hunger", "colour": "#DDA63A"},
    3: {"goal": 3, "name": "Good health and well-being", "colour": "#4C9F38"},
    4: {"goal": 4, "name": "Quality education", "colour": "#C5192D"},
    5: {"goal": 5, "name": "Gender equality", "colour": "#FF3A21"},
    6: {"goal": 6, "name": "Clean water and sanitation", "colour": "#26BDE2"},
    7: {"goal": 7, "name": "Affordable and clean energy", "colour": "#FCC30B"},
    8: {"goal": 8, "name": "Decent work and economic growth", "colour": "#A21942"},
    9: {
        "goal": 9,
        "name": "Industry, innovation and infrastructure",
        "colour": "#FD6925",
    },
    10: {"goal": 10, "name": "Reduced inequalities", "colour": "#DD1367"},
    11: {
        "goal": 11,
        "name": "Sustainable cities and communities",
        "colour": "#FD9D24",
    },
    12: {
        "goal": 12,
        "name": "Responsible consumption and production",
        "colour": "#BF8B2E",
    },
    13: {"goal": 13, "name": "Climate action", "colour": "#3F7E44"},
    14: {"goal": 14, "name": "Life below water", "colour": "#0A97D9"},
    15: {"goal": 15, "name": "Life on land", "colour": "#56C02B"},
    16: {
        "goal": 16,
        "name": "Peace, justice and strong institutions",
        "colour": "#00689D",
    },
    17: {"goal": 17, "name": "Partnerships for the goals", "colour": "#19486A"},
}

_SECTOR_RULES: list[tuple[str, Optional[int], re.Pattern[str]]] = [
    (
        "Education",
        4,
        re.compile(
            r"\beducat|\bschool|\blearning\b|[ée]ducation|educaci[oó]n|\bteach|"
            r"early childhood|\bECD\b|pre-service|curricul",
            re.I,
        ),
    ),
    (
        "Health",
        3,
        re.compile(
            r"\bhealth\b|sant[ée]|\bsalud\b|immuni[sz]|vaccin|\bpolio\b|malaria|"
            r"\bHIV\b|epidemi|\bnurs(e|ing)\b|first aid|pre-hospital|\bmedical\b|"
            r"maternal|newborn|\bMHPSS\b",
            re.I,
        ),
    ),
    (
        "Child protection",
        16,
        re.compile(
            r"child protection|protecci[oó]n (de la )?ni[ñn]ez|"
            r"protection de l.enfant|justice (pour|for) (les )?enfants|"
            r"juvenile justice|violence against children|children on the move",
            re.I,
        ),
    ),
    (
        "Nutrition",
        2,
        re.compile(
            r"nutrition|breastfeeding|\bBFHI\b|food security|\bIYCF\b|"
            r"stunting|malnutrition",
            re.I,
        ),
    ),
    (
        "WASH",
        6,
        re.compile(r"\bWASH\b|\bwater\b|sanitation|hygiene|\beau\b", re.I),
    ),
    (
        "Gender",
        5,
        re.compile(
            r"\bgender\b|\bGBV\b|gender-based|women.s empowerment|\bPSEA\b",
            re.I,
        ),
    ),
    (
        "Social protection",
        1,
        re.compile(
            r"social protection|social policy|cash transfer|\(cash\)|poverty|"
            r"child wellbeing|social inclusion",
            re.I,
        ),
    ),
    (
        "Climate & environment",
        13,
        re.compile(r"climate|environment|environnement|resilien", re.I),
    ),
    (
        "Disability inclusion",
        10,
        re.compile(r"disabilit|inclusive education", re.I),
    ),
    (
        "Emergencies",
        None,
        re.compile(
            r"emergenc|humanitarian|\bcrisis\b|disaster|\bDRR\b|\bDRM\b|"
            r"preparedness|\brefugee|displac|\bsurge\b",
            re.I,
        ),
    ),
    (
        "Behaviour change",
        None,
        re.compile(
            r"\bSBC\b|behaviou?r change|\bC4D\b|community engagement|"
            r"social mobili[sz]ation",
            re.I,
        ),
    ),
    (
        "Adolescents & youth",
        None,
        re.compile(r"adolescen|\byouth\b|young people|\bUPSHIFT\b", re.I),
    ),
]

# Public Sector filter labels (Package 2 browse map). Legacy title-only
# _SECTOR_RULES remain for reference; facts_of uses the classifier+org merge.
SECTORS: tuple[str, ...] = BROWSE_SECTORS

_BROWSE_DEFAULT_SDG: dict[str, Optional[int]] = {
    "Health": 3,
    "Education": 4,
    "Protection": 16,
    "WASH & water": 6,
    "Food & agriculture": 2,
    "Climate & nature": 13,
    "Humanitarian": None,
    "Peace & governance": 16,
    "Economic opportunity": 8,
    "Evidence & learning": None,
}
SECTOR_SDG: dict[str, Optional[dict[str, Any]]] = {
    name: (SDG[n] if n is not None and n in SDG else None)
    for name, n in _BROWSE_DEFAULT_SDG.items()
}
# Ensure every browse label is present even when SDG meta is incomplete.
for _browse in SECTORS:
    SECTOR_SDG.setdefault(_browse, None)

# English-only in W-42. FR/ES/PT function rules come later.
# "Programme management" is narrow: manager/management/head of, not "Programme Officer".
_FUNCTION_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "M&E",
        re.compile(
            r"\bM&E\b|\bMEL\b|monitoring.{0,20}evaluation|evaluation.{0,20}learning|"
            r"monitoring, evaluation|\bMEAL\b",
            re.I,
        ),
    ),
    (
        "Finance",
        re.compile(
            r"\bfinance\b|\bbudget\b|\baccountant\b|\btreasury\b|financial management",
            re.I,
        ),
    ),
    (
        "HR",
        re.compile(
            r"human resources|\bHR\b|people operations|talent acquisition|"
            r"\brecruitment\b",
            re.I,
        ),
    ),
    (
        "Logistics/Supply",
        re.compile(
            r"\blogistics\b|supply chain|\bprocurement\b|\bwarehouse\b|"
            r"supply management",
            re.I,
        ),
    ),
    (
        "Communications",
        re.compile(
            r"\bcommunications?\b|media relations|public information|\bcomms\b",
            re.I,
        ),
    ),
    (
        "Partnerships",
        re.compile(r"\bpartnerships?\b|external relations|donor relations", re.I),
    ),
    (
        "Legal",
        re.compile(r"\blegal\b|\bcounsel\b|\battorney\b|\blawyer\b", re.I),
    ),
    (
        "IT",
        re.compile(
            r"\binformation technology\b|\bICT\b|software engineer|"
            r"systems administrator|\bDevOps\b",
            re.I,
        ),
    ),
    (
        "Fundraising",
        re.compile(r"fundrais|resource mobili[sz]ation|\bphilanthropy\b", re.I),
    ),
    (
        "Programme management",
        re.compile(
            r"programme management|program management|"
            r"\bprogramme manager\b|\bprogram manager\b|"
            r"head of programme|head of program|"
            r"chief of party|\bproject manager\b",
            re.I,
        ),
    ),
]

FUNCTIONS: tuple[str, ...] = tuple(name for name, _ in _FUNCTION_RULES)

_NO_STEP = {
    "A": 1,
    "B": 2,
    "C": 3,
    "D": 4,
    "E": 5,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
}

_MIN_YEARS: dict[str, dict[str, int]] = {
    "P": {"1": 0, "2": 2, "3": 5, "4": 7, "5": 10},
    "D": {"1": 15, "2": 15},
    "NO": {"1": 1, "2": 2, "3": 5, "4": 8, "5": 10},
    "G": {"1": 0, "2": 1, "3": 2, "4": 3, "5": 5, "6": 7, "7": 10},
}

_GRADE_RE = re.compile(r"\b(P|NO|G|GS|D)[- ]?([1-7]|[A-E])\b")
_DURATION_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(months?|mois|meses|weeks?|semaines|days?|jours)\b",
    re.I,
)
_GRADE_DESC_RE = re.compile(
    r"(?:grade|appointment|level|post(?:ing)?)\s+(?:of\s+|at\s+)?"
    r"(P|NO|G|GS|D)[- ]?([1-7]|[A-E])\b|"
    r"\bat\s+(P|NO|G|GS|D)[- ]?([1-7]|[A-E])\b",
    re.I,
)
# Cued lengths only — not "6 months of experience" or "within 6 months".
_DURATION_MONTH_RE = re.compile(
    r"(?:for|duration(?:\s+of)?|period(?:\s+of)?)\s+"
    r"(\d+(?:[.,]\d+)?)\s*(months?|mois|meses)\b",
    re.I,
)
# Commas between MEL terms are allowed (Oxford-comma titles). Parentheses and
# '#' still bound the span so a long title cannot bridge unrelated words.
_MEL_LEARNING_RE = re.compile(
    r"(monitoring|evaluation|accountability|reporting)[^#()]{0,60}\blearning\b|"
    r"\blearning and reporting\b|"
    r"\blearning,?\s+and\s+evaluation\b",
    re.I,
)
# Listing prefixes such as "Batch recruitment:" name how the post is advertised,
# not the role's function.
_BATCH_RECRUITMENT_RE = re.compile(r"(?i)^\s*batch\s+recruitment\s*:\s*")

# Stored employer text → demo contract union. Unmapped values leave the title result.
# Intern uses a word boundary so "International …" is not Internship (must-fix review).
# Contract coverage (P2): never map bare Full-time / FULL_TIME / Regular Full-time.
_CONTRACT_TYPE_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bintern(?:ship)?s?\b", re.I), "Internship"),
    (re.compile(r"\bfellow(?:ship)?s?\b", re.I), "Fellowship"),
    (
        re.compile(r"consult|\bcontractors?\b|\bfreelance\b", re.I),
        "Consultancy",
    ),
    (
        re.compile(
            r"\bTA\b|temporary|temporaire|364\s*days|temp(?:orary)?\s+appointment|"
            r"\bmax[\s-]?term\b|\blimited[\s-]?term\b|\bFTC\b",
            re.I,
        ),
        "Temporary",
    ),
    (
        re.compile(
            r"\bFT\b|\bFTA\b|fixed[\s-]?term|continuing|permanent|"
            r"fixed\s+term\s+appointment",
            re.I,
        ),
        "Fixed term",
    ),
]

# Labeled field lines in a job description (Contract coverage §4.2).
_LABELED_CONTRACT_RE = re.compile(
    r"(?i)(?:type of contract|contract type|employment type|"
    r"contractual arrangement|appointment type)\s*[:\-–]\s*"
    r"([^\n\r.]{1,80})"
)

def _without_mel_learning(text: str) -> str:
    return _MEL_LEARNING_RE.sub(" ", text)


def _sectors_of(title: str) -> list[str]:
    clean = _without_mel_learning(title)
    return [name for name, _, pattern in _SECTOR_RULES if pattern.search(clean)]


def _functions_of(title: str) -> list[str]:
    clean = _BATCH_RECRUITMENT_RE.sub("", title)
    return [name for name, pattern in _FUNCTION_RULES if pattern.search(clean)]


def _sdgs_of(sectors: list[str]) -> list[dict[str, Any]]:
    seen: set[int] = set()
    out: list[dict[str, Any]] = []
    for sector in sectors:
        sdg = SECTOR_SDG.get(sector)
        if sdg and sdg["goal"] not in seen:
            seen.add(sdg["goal"])
            out.append(dict(sdg))
    return out


def _contract_of(text: str) -> Optional[str]:
    if re.search(
        r"\bintern(ship)?\b|\bstagiaire\b|\bpasant[ií]a\b|\bestagi[aá]rio",
        text,
        re.I,
    ):
        return "Internship"
    if re.search(r"\bfellow(ship)?\b", text, re.I):
        return "Fellowship"
    if re.search(
        r"consult(ant|ancy|ante|ance|oría|oria|or)\b|\bconsultor",
        text,
        re.I,
    ):
        return "Consultancy"
    if re.search(r"\bTA\b|temporary|temporaire|\b364 days\b", text, re.I):
        return "Temporary"
    if re.search(r"\bFT\b|fixed[- ]term|\bFTA\b|continuing|permanent", text, re.I):
        return "Fixed term"
    return None


def _grade_of(text: str) -> Optional[str]:
    match = _GRADE_RE.search(text)
    if not match:
        return None
    kind = "G" if match.group(1) == "GS" else match.group(1)
    return f"{kind}-{match.group(2)}"


def _level_of(
    title: str, grade: Optional[str], contract: Optional[str]
) -> Optional[str]:
    if contract in ("Internship", "Fellowship"):
        return "Entry"
    if grade:
        kind, step = grade.split("-", 1)
        if kind == "P":
            try:
                n = int(step)
            except ValueError:
                n = -1
            if n <= 2:
                return "Entry"
            if n == 3:
                return "Mid-career"
            return "Senior"
        if kind == "D":
            return "Leadership"
        if kind == "G":
            return "Support staff"
        if kind == "NO":
            mapped = _NO_STEP.get(step)
            if mapped == 1:
                return "Entry"
            if mapped is not None and mapped <= 3:
                return "Mid-career"
            if mapped is not None:
                return "Senior"
    if re.search(r"\b(chief|head of|director|representative)\b", title, re.I):
        return "Leadership"
    if re.search(r"\bsenior\b", title, re.I):
        return "Senior"
    return None


def typical_experience(grade: str) -> Optional[str]:
    kind, step = grade.split("-", 1)
    key = str(_NO_STEP.get(step, "")) if kind == "NO" else step
    years = _MIN_YEARS.get(kind, {}).get(key)
    if years is None:
        return None
    if years == 0:
        return "usually no minimum experience"
    if kind == "D" and step == "2":
        return f"usually more than 15 years{_APOS} experience"
    return f"usually {years}+ years{_APOS} experience"


def _duration_of(text: str) -> Optional[str]:
    match = _DURATION_RE.search(text)
    if not match:
        return None
    number = match.group(1).replace(",", ".")
    unit = match.group(2).lower()
    if unit.startswith("mo") or unit.startswith("mes"):
        en = "month"
    elif unit.startswith("w") or unit.startswith("sem"):
        en = "week"
    else:
        en = "day"
    plural = "" if number == "1" else "s"
    return f"{number} {en}{plural}"


def _open_to_of(text: str, grade: Optional[str]) -> Optional[str]:
    # Require candidates/applicants/only / recruited — not "open to international travel"
    # and not bare "international development".
    if re.search(
        r"international candidates only|"
        r"open (for|to) international only\b|"
        r"open (for|to) international(?:\s+candidates|\s+applicants)(?:\s+only)?\b|"
        r"\binternationally recruited\b|"
        r"\ball nationalit(?:y|ies)\b|"
        r"\bany nationality\b|"
        r"regardless of nationality",
        text,
        re.I,
    ):
        return "International"
    # `(?<![A-Za-z])national\)` keeps "(national)" and blocks "(International)".
    if re.search(
        r"nationals? only|open to nationals|ressortissants|"
        r"\bnational consultant|\(national\)|(?<![A-Za-z])national\)",
        text,
        re.I,
    ):
        return "Nationals"
    if grade and re.match(r"^(NO|G)-", grade):
        return "Nationals"
    if grade and re.match(r"^(P|D)-", grade):
        return "International"
    return None


def map_contract_type(stored: Optional[str]) -> Optional[str]:
    """Map a stored employer contract_type into the demo union, or None if unmapped."""
    if not stored or not str(stored).strip():
        return None
    text = str(stored).strip()
    for pattern, label in _CONTRACT_TYPE_MAP:
        if pattern.search(text):
            return label
    return None


def _grade_of_description(text: str) -> Optional[str]:
    """Grade from description only with a local cue (not a visa or annex code)."""
    match = _GRADE_DESC_RE.search(text)
    if not match:
        return None
    kind_raw = match.group(1) or match.group(3)
    step = match.group(2) or match.group(4)
    kind = "G" if kind_raw.upper() == "GS" else kind_raw.upper()
    if kind == "NO":
        return f"NO-{step.upper() if step.isalpha() else step}"
    return f"{kind}-{step.upper() if step.isalpha() else step}"


def _contract_of_description(text: str) -> Optional[str]:
    """Prefer explicit consult/intern labels; staff words need an appointment cue."""
    if re.search(
        r"consult(?:ants?|ancies|ancy|ante|ance|oría|oria|ors?)\b|"
        r"\bconsultors?\b|\bcontractors?\b|\bfreelance\b",
        text,
        re.I,
    ):
        return "Consultancy"
    if re.search(r"\bfellow(ship)?\b", text, re.I):
        return "Fellowship"
    if re.search(
        r"\binternship\b(?!\s+programme|\s+program)|\bstagiaire\b|"
        r"\bpasant[ií]a\b|\bestagi[aá]rio",
        text,
        re.I,
    ):
        return "Internship"
    # permanent/continuing/temporary only with a contract/appointment cue —
    # not "permanently based" or "temporary accommodation".
    # Also: "this is a … fixed-term employment" (Contract coverage labeled phrases).
    if re.search(
        r"(?:\bFT\b|\bFTA\b|fixed[- ]term|"
        r"(?:continuing|permanent)\s+(?:appointment|contract|post|position)|"
        r"(?:appointment|contract)\s+(?:is\s+)?(?:continuing|permanent)|"
        r"this is a\b[^\n.]{0,60}?fixed[- ]term\s+"
        r"(?:appointment|contract|employment))",
        text,
        re.I,
    ):
        return "Fixed term"
    if re.search(
        r"(?:\bTA\b|\b364 days\b|"
        r"temporary\s+(?:appointment|contract|post|position)|"
        r"(?:appointment|contract)\s+(?:is\s+)?temporary|"
        r"\btemporaire\b|"
        r"this is a\b[^\n.]{0,60}?temporary\s+"
        r"(?:appointment|contract|employment))",
        text,
        re.I,
    ):
        return "Temporary"
    return None


def _contract_from_labeled_description(text: str) -> Optional[str]:
    """Map ``Contract type: …`` style fields; ignore bare 'This is a … role'."""
    if not text:
        return None
    for match in _LABELED_CONTRACT_RE.finditer(text):
        mapped = map_contract_type(match.group(1))
        if mapped is not None:
            return mapped
    return None


def _duration_of_description(text: str) -> Optional[str]:
    """Prefer an explicit for/duration/period length over experience or notice prose."""
    match = _DURATION_MONTH_RE.search(text)
    if match:
        number = match.group(1).replace(",", ".")
        plural = "" if number == "1" else "s"
        return f"{number} month{plural}"
    match = re.search(
        r"(?:for|duration(?:\s+of)?|period(?:\s+of)?)\s+"
        r"(\d+(?:[.,]\d+)?)\s*(weeks?|semaines|days?|jours)\b",
        text,
        re.I,
    )
    if not match:
        return None
    number = match.group(1).replace(",", ".")
    unit = match.group(2).lower()
    en = "week" if unit.startswith("w") or unit.startswith("sem") else "day"
    plural = "" if number == "1" else "s"
    return f"{number} {en}{plural}"


def _fill_precision_gaps(
    title_facts: dict[str, Any],
    description_prefix: str,
    *,
    description_full: Optional[str] = None,
) -> None:
    """Fill only high-precision empty fields from a capped description prefix.

    Contract may also use labeled fields / appointment cues deeper in the JD
    (Contract coverage plan §4.2) when still empty after the prefix.
    Open to phrases may use the same deep window (phrases only; not grade) when
    still empty after the prefix — Package D Open to investigate, 5 December 2026.
    """
    if not description_prefix and not description_full:
        return
    prefix = description_prefix or ""
    if title_facts["grade"] is None and prefix:
        title_facts["grade"] = _grade_of_description(prefix)
    if title_facts["contract"] is None and prefix:
        title_facts["contract"] = _contract_of_description(prefix)
    if title_facts["contract"] is None and description_full:
        scanned = description_full[:DESCRIPTION_CONTRACT_SCAN_LIMIT]
        title_facts["contract"] = _contract_from_labeled_description(scanned)
        if title_facts["contract"] is None and len(scanned) > DESCRIPTION_PREFIX_LIMIT:
            # Appointment-cue branch only on the remainder (same detector).
            title_facts["contract"] = _contract_of_description(
                scanned[DESCRIPTION_PREFIX_LIMIT:]
            )
    if title_facts["duration"] is None and prefix:
        title_facts["duration"] = _duration_of_description(prefix)
    if title_facts["openTo"] is None and prefix:
        # Grade-derived open-to uses the (possibly just filled) grade; explicit
        # nationals/international phrases also apply from the description.
        title_facts["openTo"] = _open_to_of(prefix, title_facts["grade"])
    if title_facts["openTo"] is None and description_full:
        # Phrases only on the deep remainder (prefix already searched; grade fill
        # still runs after this in facts_of when openTo remains empty).
        scanned = description_full[:DESCRIPTION_CONTRACT_SCAN_LIMIT]
        if len(scanned) > DESCRIPTION_PREFIX_LIMIT:
            title_facts["openTo"] = _open_to_of(
                scanned[DESCRIPTION_PREFIX_LIMIT:], None
            )


def facts_of(
    title: str,
    description: Optional[str] = None,
    *,
    contract_type: Optional[str] = None,
    is_remote: Optional[bool] = None,
    advert_language: Optional[str] = None,
    has_deadline: bool = False,
    rolling_text: Optional[str] = None,
    source_id: Optional[str] = None,
    org_name: Optional[str] = None,
) -> dict[str, Any]:
    """
    Work out title facts for one job.

    Sectors/SDGs/roles come from sector_classifier + org focus merge. Legacy
    title function rules still fill ``functions``. Description (capped) may fill
    grade, contract, duration, and open-to when still empty. Remote uses the
    shared modality detector over the full description. Stored capture fields
    override only when they map into the fixed lists; unmapped values leave the
    title/description result. is_remote overrides only when True. rolling is
    True only when the job has no fixed deadline and its description explicitly
    states rolling review or open-until-filled.
    """
    title = title or ""
    grade = _grade_of(title)
    contract = _contract_of(title)
    functions = _functions_of(title)
    sector = merge_sector_facts(
        title,
        description,
        source_id=source_id,
        org_name=org_name,
    )
    rolling_source = rolling_text if rolling_text is not None else description
    facts: dict[str, Any] = {
        "contract": contract,
        "grade": grade,
        "duration": _duration_of(title),
        "openTo": _open_to_of(title, grade),
        "remote": remote_from_texts(title, description),
        "modality": modality_from_texts(title, description),
        # T2-09 debug: canonical token; public chips still use modality / remote.
        "work_modality": classify_work_modality(title, description),
        # Package B2: never-null language from shared detector (stored → title → JD).
        "language": detect_advert_language(
            title, description, stored=advert_language
        ),
        "sectors": list(sector["sectors"]),
        "sdgs": list(sector["sdgs"]),
        "level": None,  # set after overrides
        "functions": functions,
        "roles": list(sector["roles"]),
        "sector_primary": list(sector["sector_primary"]),
        "sdg_primary": list(sector["sdg_primary"]),
        "sector_job": list(sector["sector_job"]),
        "sector_org": list(sector["sector_org"]),
        "sector_provenance": sector["sector_provenance"],
        "rolling": False if has_deadline else is_rolling_deadline(rolling_source),
    }

    if description:
        prefix = description[:DESCRIPTION_PREFIX_LIMIT]
        _fill_precision_gaps(facts, prefix, description_full=description)

    mapped_contract = map_contract_type(contract_type)
    if mapped_contract is not None:
        facts["contract"] = mapped_contract

    if is_remote is True:
        facts["remote"] = True
        if not facts.get("modality"):
            facts["modality"] = "Remote"


    # Open-to from grade when still empty after description/overrides.
    if facts["openTo"] is None and facts["grade"] is not None:
        facts["openTo"] = _open_to_of("", facts["grade"])

    facts["level"] = _level_of(title, facts["grade"], facts["contract"])
    return facts


def grade_hint(grade: str) -> str:
    kind, step = grade.split("-", 1)
    exp = typical_experience(grade)
    masters = f"master{_APOS}s"
    tail = (
        f"; {exp} (UN standard with a {masters} degree; agencies vary)"
        if exp
        else ""
    )
    if kind == "P":
        return f"UN Professional grade {grade}: internationally recruited{tail}"
    if kind == "D":
        return f"UN Director grade {grade}{tail}"
    if kind == "NO":
        return f"UN National Officer grade {grade}: for nationals of the country{tail}"
    if kind == "G":
        return f"UN General Service grade {grade}: locally recruited{tail}"
    return f"Grade {step}"
