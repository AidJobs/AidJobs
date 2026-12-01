"""Merge job classifier + organisation focus into W-42 sector facts (Package 2).

Deterministic rules from docs/architecture/sector-coverage-plan.md §5.
No database writes; pure functions used by title_facts.facts_of.
"""
from __future__ import annotations

from typing import Any, Optional

from core.browse_sectors import browse_of_fine, normalise_sector_token
from core.org_focus import lookup_org_focus, org_browse_sectors
from core.sector_classifier import classify_job

_MAX_SECTORS = 2
_MAX_SDGS = 2
_MAX_ROLES = 2

# Official SDG display metadata (subset used on the public site).
SDG_META: dict[int, dict[str, Any]] = {
    1: {"goal": 1, "name": "No poverty", "colour": "#E5243B"},
    2: {"goal": 2, "name": "Zero hunger", "colour": "#DDA63A"},
    3: {"goal": 3, "name": "Good health and well-being", "colour": "#4C9F38"},
    4: {"goal": 4, "name": "Quality education", "colour": "#C5192D"},
    5: {"goal": 5, "name": "Gender equality", "colour": "#FF3A21"},
    6: {"goal": 6, "name": "Clean water and sanitation", "colour": "#26BDE2"},
    7: {"goal": 7, "name": "Affordable and clean energy", "colour": "#FCC30B"},
    8: {"goal": 8, "name": "Decent work and economic growth", "colour": "#A21942"},
    9: {"goal": 9, "name": "Industry, innovation and infrastructure", "colour": "#FD6925"},
    10: {"goal": 10, "name": "Reduced inequalities", "colour": "#DD1367"},
    11: {"goal": 11, "name": "Sustainable cities and communities", "colour": "#FD9D24"},
    12: {"goal": 12, "name": "Responsible consumption and production", "colour": "#BF8B2E"},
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


def _sdg_row(n: int, provenance: str) -> dict[str, Any]:
    meta = SDG_META.get(n)
    if meta is None:
        return {"goal": n, "name": f"SDG {n}", "colour": "#888888", "provenance": provenance}
    out = dict(meta)
    out["provenance"] = provenance
    return out


def _sector_row(
    *,
    browse: str,
    fine: Optional[str],
    provenance: str,
) -> dict[str, Any]:
    return {
        "id": fine or browse,
        "label": browse,
        "browse": browse,
        "fine": fine,
        "provenance": provenance,
    }


def merge_sector_facts(
    title: str,
    description: Optional[str] = None,
    *,
    source_id: Optional[str] = None,
    org_name: Optional[str] = None,
) -> dict[str, Any]:
    """Run classifier + org lookup and apply §5 merge rules.

    Returns additive sector fields plus backward-compatible ``sectors`` /
    ``sdgs`` / ``roles`` lists for the public wire.
    """
    classified = classify_job(title or "", description or "", org_name=org_name)
    job_domains: list[str] = list(classified.get("impact_domain") or [])
    job_sdgs: list[int] = [int(n) for n in (classified.get("sdgs") or [])]
    roles: list[str] = list(classified.get("functional_role") or [])[:_MAX_ROLES]

    profile = lookup_org_focus(source_id=source_id, org_name=org_name)
    org_browse = org_browse_sectors(profile) if profile else []
    org_sdgs: list[int] = list(profile.org_sdgs) if profile else []

    sector_job: list[dict[str, Any]] = []
    for domain in job_domains:
        browse = browse_of_fine(domain)
        if not browse:
            continue
        sector_job.append(
            _sector_row(browse=browse, fine=domain, provenance="job")
        )

    sector_org: list[dict[str, Any]] = []
    for browse in org_browse:
        sector_org.append(_sector_row(browse=browse, fine=None, provenance="org"))

    sector_primary: list[dict[str, Any]] = []
    provenance = None
    if sector_job:
        provenance = "job"
        # Cap by unique browse label, prefer first (highest-confidence) fine domains.
        seen_browse: set[str] = set()
        for row in sector_job:
            b = row["browse"]
            if b in seen_browse:
                continue
            seen_browse.add(b)
            sector_primary.append(row)
            if len(sector_primary) >= _MAX_SECTORS:
                break
    elif sector_org:
        provenance = "org"
        sector_primary = sector_org[:_MAX_SECTORS]

    sdg_primary: list[dict[str, Any]] = []
    if provenance == "job" and job_sdgs:
        for n in job_sdgs[:_MAX_SDGS]:
            sdg_primary.append(_sdg_row(n, "job"))
    elif provenance == "org" and org_sdgs:
        for n in org_sdgs[:_MAX_SDGS]:
            if n in SDG_META or True:
                sdg_primary.append(_sdg_row(n, "org"))

    # Backward-compatible flat lists used by existing clients.
    sectors = [row["browse"] for row in sector_primary]
    sdgs = [
        {
            "goal": row["goal"],
            "name": row["name"],
            "colour": row["colour"],
        }
        for row in sdg_primary
    ]

    return {
        "sectors": sectors,
        "sdgs": sdgs,
        "roles": roles,
        "sector_primary": sector_primary,
        "sdg_primary": sdg_primary,
        "sector_job": sector_job,
        "sector_org": sector_org,
        "sector_provenance": provenance,
        # Raw classifier slice for admin / debug.
        "classifier": {
            "impact_domain": job_domains,
            "sdgs": job_sdgs,
            "functional_role": roles,
            "enrichment_version": classified.get("enrichment_version"),
        },
    }


def sector_filter_values(facts: dict[str, Any]) -> list[str]:
    """Browse labels used for Sector filter matching (job ∪ org primary)."""
    primary = facts.get("sector_primary") or []
    out: list[str] = []
    for row in primary:
        if isinstance(row, dict):
            browse = row.get("browse") or normalise_sector_token(str(row.get("label") or ""))
            if browse and browse not in out:
                out.append(browse)
        elif isinstance(row, str):
            browse = normalise_sector_token(row)
            if browse and browse not in out:
                out.append(browse)
    if out:
        return out
    # Fall back to legacy string sectors.
    for s in facts.get("sectors") or []:
        browse = normalise_sector_token(str(s))
        if browse and browse not in out:
            out.append(browse)
    return out
