"""Pure IRS EO BMF name matching for T2-05 Slice C.

No database or network I/O. Active STATUS and school/hospital name heuristics
align with ``tools/survey/us_state_counts.py``. BMF download:
``python tools/survey/us_state_counts.py download`` (cache under
``tools/survey/raw/``; see ``docs/architecture/t2-05-slice-c-irs-bmf-path-2026-12-17.md``).

Primary match key: exact equality of normalized NAME (uppercase, collapse
whitespace, strip punctuation except spaces, optional leading THE/).
Secondary key also drops Inc/LLC/Corp/Foundation suffixes — available for
inspection, not used for auto-match in this slice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

# Active exemption statuses (Pub 5926 / eo-info); same as us_state_counts.ACTIVE_STATUS.
ACTIVE_STATUS = frozenset({"01", "02", "25"})

FOUNDATION_SCHOOL = "11"
FOUNDATION_HOSPITAL = "12"
FOUNDATION_COLLEGE_GOV = "13"

# Copied from tools/survey/us_state_counts.py — do not diverge without owner approval.
SCHOOL_NAME_RE = re.compile(
    r"\b("
    r"SCHOOL\s+DISTRICT|BOARD\s+OF\s+EDUCATION|PUBLIC\s+SCHOOLS|"
    r"COMMUNITY\s+COLLEGE|JUNIOR\s+COLLEGE|STATE\s+UNIVERSITY|"
    r"UNIVERSITY\s+OF\b|\bUNIVERSITY\b|"
    r"\bCOLLEGE\b|"
    r"PARENT[- ]TEACHER|^\s*PTA\b|\bPTA\s|\bPTO\s|"
    r"HIGH\s+SCHOOL|MIDDLE\s+SCHOOL|ELEMENTARY\s+SCHOOL|"
    r"CHARTER\s+SCHOOL|INDEPENDENT\s+SCHOOL"
    r")\b",
    re.IGNORECASE,
)

HOSPITAL_NAME_RE = re.compile(
    r"\b("
    r"HOSPITAL|MEDICAL\s+CENTER|HEALTH\s+SYSTEM|HEALTHCARE\s+SYSTEM|"
    r"HEALTH\s+CARE\s+SYSTEM|REGIONAL\s+MEDICAL|CHILDREN'?S\s+HOSPITAL"
    r")\b",
    re.IGNORECASE,
)

_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_WS_RE = re.compile(r"\s+")
_LEADING_THE_RE = re.compile(r"^(THE|A|AN)\s+", re.IGNORECASE)
# Secondary key only: legal-entity / foundation tail words.
_SUFFIX_RE = re.compile(
    r"\b("
    r"INCORPORATED|INC|LLC|L\.?L\.?C\.?|CORPORATION|CORP|"
    r"FOUNDATION|FOUND|"
    r"COMPANY|CO|LTD|LIMITED|"
    r"ASSOCIATION|ASSN|ASSOC"
    r")\b\.?",
    re.IGNORECASE,
)

MATCH_BASIS_BMF_NAME = "irs_bmf_name"
MATCH_BASIS_UNMATCHED = "unmatched"

STATUS_MATCHED = "matched"
STATUS_AMBIGUOUS = "ambiguous"
STATUS_UNMATCHED = "unmatched"


@dataclass(frozen=True)
class BmfRecord:
    ein: str
    name: str
    status: str
    subsection: str
    foundation: str


@dataclass(frozen=True)
class MatchResult:
    """Outcome of matching one organisation name against the BMF index."""

    status: str
    organisation_name: str
    normalised_name: str
    normalised_name_secondary: str
    ein: str | None = None
    irs_subsection: str | None = None
    ein_match_basis: str | None = None
    excluded_reason: str | None = None
    candidate_eins: tuple[str, ...] = ()
    bmf_name: str | None = None
    foundation: str | None = None


def normalize_name(name: str | None, *, drop_leading_article: bool = True) -> str:
    """Primary match key: upper, collapse whitespace, strip punctuation (keep spaces)."""
    text = (name or "").strip().upper()
    if not text:
        return ""
    text = _PUNCT_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    if drop_leading_article:
        text = _LEADING_THE_RE.sub("", text).strip()
    return text


def normalize_name_secondary(name: str | None) -> str:
    """Secondary key: primary normalize, then drop Inc/LLC/Corp/Foundation-style tails."""
    text = normalize_name(name)
    if not text:
        return ""
    while True:
        updated = _SUFFIX_RE.sub(" ", text)
        updated = _WS_RE.sub(" ", updated).strip()
        if updated == text:
            break
        text = updated
    return text


def d5_excluded_reason(record: BmfRecord | Mapping[str, Any]) -> str | None:
    """D-5 phase-1 outs for Slice C (university/hospital/c5/c6) plus non-c3.

    Museums / media / institutes are not excluded by name alone.
    Order: subsection c5/c6, then school/university, then hospital, then other non-c3.
    """
    if isinstance(record, BmfRecord):
        subsection = (record.subsection or "").strip()
        foundation = (record.foundation or "").strip()
        name = record.name or ""
    else:
        subsection = str(record.get("SUBSECTION") or record.get("subsection") or "").strip()
        foundation = str(record.get("FOUNDATION") or record.get("foundation") or "").strip()
        name = str(record.get("NAME") or record.get("name") or "")

    if subsection == "05":
        return "c5"
    if subsection == "06":
        return "c6"
    if foundation in {FOUNDATION_SCHOOL, FOUNDATION_COLLEGE_GOV} or SCHOOL_NAME_RE.search(name):
        return "university"
    if foundation == FOUNDATION_HOSPITAL or HOSPITAL_NAME_RE.search(name):
        return "hospital"
    if subsection != "03":
        return "non_c3"
    return None


def bmf_record_from_row(row: Mapping[str, Any]) -> BmfRecord | None:
    """Build a BmfRecord from a CSV dict row; None if EIN or NAME missing."""
    ein = str(row.get("EIN") or "").strip()
    name = str(row.get("NAME") or "").strip()
    if not ein or not name:
        return None
    return BmfRecord(
        ein=ein,
        name=name,
        status=str(row.get("STATUS") or "").strip(),
        subsection=str(row.get("SUBSECTION") or "").strip(),
        foundation=str(row.get("FOUNDATION") or "").strip(),
    )


def build_bmf_name_index(
    rows: Iterable[Mapping[str, Any] | BmfRecord],
) -> dict[str, list[BmfRecord]]:
    """Index active BMF rows by primary normalized NAME; one record per EIN."""
    by_ein: dict[str, BmfRecord] = {}
    for raw in rows:
        if isinstance(raw, BmfRecord):
            record = raw
        else:
            record = bmf_record_from_row(raw)
            if record is None:
                continue
        if record.status not in ACTIVE_STATUS:
            continue
        # First sighting wins (eo1–eo4 may overlap on EIN).
        by_ein.setdefault(record.ein, record)

    index: dict[str, list[BmfRecord]] = {}
    for record in by_ein.values():
        key = normalize_name(record.name)
        if not key:
            continue
        index.setdefault(key, []).append(record)
    return index


def match_organisation_name(
    organisation_name: str,
    index: Mapping[str, list[BmfRecord]],
) -> MatchResult:
    """Strict primary-name match against an active BMF index."""
    primary = normalize_name(organisation_name)
    secondary = normalize_name_secondary(organisation_name)
    if not primary:
        return MatchResult(
            status=STATUS_UNMATCHED,
            organisation_name=organisation_name,
            normalised_name=primary,
            normalised_name_secondary=secondary,
            ein_match_basis=None,
        )

    hits = list(index.get(primary) or [])
    if not hits:
        return MatchResult(
            status=STATUS_UNMATCHED,
            organisation_name=organisation_name,
            normalised_name=primary,
            normalised_name_secondary=secondary,
        )

    by_ein: dict[str, BmfRecord] = {}
    for hit in hits:
        by_ein.setdefault(hit.ein, hit)
    eins = tuple(sorted(by_ein))
    if len(eins) > 1:
        return MatchResult(
            status=STATUS_AMBIGUOUS,
            organisation_name=organisation_name,
            normalised_name=primary,
            normalised_name_secondary=secondary,
            candidate_eins=eins,
        )

    record = by_ein[eins[0]]
    return MatchResult(
        status=STATUS_MATCHED,
        organisation_name=organisation_name,
        normalised_name=primary,
        normalised_name_secondary=secondary,
        ein=record.ein,
        irs_subsection=record.subsection or None,
        ein_match_basis=MATCH_BASIS_BMF_NAME,
        excluded_reason=d5_excluded_reason(record),
        candidate_eins=eins,
        bmf_name=record.name,
        foundation=record.foundation or None,
    )


def match_organisations(
    organisations: Iterable[Mapping[str, Any]],
    index: Mapping[str, list[BmfRecord]],
    *,
    name_key: str = "name",
) -> list[dict[str, Any]]:
    """Match each org mapping; returns apply-ready dicts plus match metadata."""
    results: list[dict[str, Any]] = []
    for org in organisations:
        name = org.get(name_key)
        if not isinstance(name, str):
            name = "" if name is None else str(name)
        matched = match_organisation_name(name, index)
        row = {
            "id": org.get("id"),
            "name": name,
            "status": matched.status,
            "normalised_name": matched.normalised_name,
            "normalised_name_secondary": matched.normalised_name_secondary,
            "ein": matched.ein,
            "irs_subsection": matched.irs_subsection,
            "ein_match_basis": (
                MATCH_BASIS_UNMATCHED
                if matched.status == STATUS_UNMATCHED
                else matched.ein_match_basis
            ),
            "excluded_reason": matched.excluded_reason,
            "candidate_eins": list(matched.candidate_eins),
            "bmf_name": matched.bmf_name,
            "foundation": matched.foundation,
            # Prior DB values (optional) for change detection in the CLI.
            "old_ein": org.get("ein"),
            "old_irs_subsection": org.get("irs_subsection"),
            "old_ein_match_basis": org.get("ein_match_basis"),
            "old_excluded_reason": org.get("excluded_reason"),
        }
        results.append(row)
    return results


def apply_payload(result: Mapping[str, Any]) -> dict[str, Any] | None:
    """Fields to write on ``--apply``, or None if this result must not auto-write.

    Writes tax fields for matched (including D-5 / non-c3 excluded) and for
    unmatched (basis ``unmatched``, ein cleared). Ambiguous never auto-writes.
    """
    status = result.get("status")
    if status == STATUS_AMBIGUOUS:
        return None
    if status == STATUS_MATCHED:
        payload = {
            "ein": result.get("ein"),
            "irs_subsection": result.get("irs_subsection"),
            "ein_match_basis": MATCH_BASIS_BMF_NAME,
            "excluded_reason": result.get("excluded_reason"),
        }
    elif status == STATUS_UNMATCHED:
        payload = {
            "ein": None,
            "irs_subsection": None,
            "ein_match_basis": MATCH_BASIS_UNMATCHED,
            "excluded_reason": None,
        }
    else:
        return None

    if (
        result.get("old_ein") == payload["ein"]
        and result.get("old_irs_subsection") == payload["irs_subsection"]
        and result.get("old_ein_match_basis") == payload["ein_match_basis"]
        and result.get("old_excluded_reason") == payload["excluded_reason"]
    ):
        return None
    return payload
