"""Pillar D: detect HTML / JobPosting JSON-LD fallback *candidates* (no reader).

Used when a structured platform path (Workday POST, ATS JSON) is refused but a public
careers HTML page may still be reachable. Detection only — never admits jobs, never
extends contract §9 POST, never solves challenges.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

# Common Workday board SPA marks (GET HTML). Presence alone is not a listing reader.
_WORKDAY_HTML_MARKS = (
    'data-automation-id="jobPostingsList"',
    'data-automation-id="jobPosting"',
    "wd-JobList",
    "wd-JobCard",
    "myworkdayjobs.com",
)


def _type_names(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _is_job_posting(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    names = _type_names(node.get("@type"))
    return any(name == "JobPosting" or name.endswith("/JobPosting") for name in names)


def _walk_job_postings(node: Any, found: List[Dict[str, Any]]) -> None:
    if isinstance(node, dict):
        if _is_job_posting(node):
            found.append(node)
        graph = node.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                _walk_job_postings(item, found)
        for key, value in node.items():
            if key == "@graph":
                continue
            _walk_job_postings(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_job_postings(item, found)


def count_job_posting_json_ld(html: str) -> int:
    """Count JobPosting nodes in application/ld+json blocks. 0 when absent or unreadable."""
    if not html or not isinstance(html, str):
        return 0
    soup = BeautifulSoup(html, "html.parser")
    found: List[Dict[str, Any]] = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text() or ""
        raw = raw.strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        _walk_job_postings(data, found)
    return len(found)


def looks_like_workday_board_html(html: str) -> bool:
    """True when the body carries common Workday board HTML marks (not CXS JSON)."""
    if not html or not isinstance(html, str):
        return False
    lower = html.lower()
    if "jobpostings" in lower and '"total"' in lower and "{" in html[:200]:
        # Likely CXS JSON mistaken for HTML — not a board page.
        return False
    return any(mark.lower() in lower for mark in _WORKDAY_HTML_MARKS)


def describe_html_fallback_candidate(
    html: str,
    *,
    challenge: bool = False,
) -> Dict[str, Any]:
    """Summarise whether HTML looks like a dual-path candidate.

    Returns a dict for tests and probe notes. Never claims the page is crawl-complete.
    """
    if challenge:
        return {
            "candidate": False,
            "json_ld_job_postings": 0,
            "workday_board_html": False,
            "note": (
                "board HTML looks like a challenge page — hold; never solve challenges "
                "(Pillar D)."
            ),
        }
    json_ld = count_job_posting_json_ld(html)
    workday_html = looks_like_workday_board_html(html)
    if json_ld > 0:
        note = (
            f"JobPosting JSON-LD present ({json_ld}); dual-path candidate for a later "
            "HTML/JSON-LD fallback reader — do not Activate as api/html until that reader "
            "ships and W-40 is re-approved (Pillar D)."
        )
        return {
            "candidate": True,
            "json_ld_job_postings": json_ld,
            "workday_board_html": workday_html,
            "note": note,
        }
    if workday_html:
        return {
            "candidate": False,
            "json_ld_job_postings": 0,
            "workday_board_html": True,
            "note": (
                "Workday board HTML marks present but no JobPosting JSON-LD; SPA cards "
                "alone stay incomplete without a dedicated GET reader — hold (Pillar D)."
            ),
        }
    return {
        "candidate": False,
        "json_ld_job_postings": 0,
        "workday_board_html": False,
        "note": (
            "board HTML readable but no JobPosting JSON-LD or Workday board marks — "
            "no dual-path candidate today (Pillar D)."
        ),
    }


def fallback_note_for_probe(html: Optional[str], *, challenge: bool = False) -> str:
    """One short sentence for the admin probe error line."""
    if html is None:
        return (
            "Fallback note: board HTML also refused or unreadable — no dual-path "
            "candidate today (Pillar D)."
        )
    return "Fallback note: " + describe_html_fallback_candidate(html, challenge=challenge)["note"]
