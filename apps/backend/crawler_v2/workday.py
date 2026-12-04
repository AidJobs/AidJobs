"""Workday public job-search recognition and listing parse (growth plan step 6).

Sources keep a normal board URL on `*.myworkdayjobs.com`. The reader maps it to the one POST
shape allowed by contract §9 / the fetch policy. No network and no database.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urljoin, urlparse, urlunparse

from contracts.reader import Request
from crawler_v2.feed_fields import iso_day, stated_total
from crawler_v2.listing_completeness import complete_catalogue, incomplete

# Page size the reader asks for. Set from a saved Workday UI response (step-0 capture); the
# fetch policy's WORKDAY_POST_MAX_LIMIT must stay at least this high. Later CXS pages often
# return total: 0 while still listing jobs — WorkdayReader keeps the page-1 total (coverage
# unlock Pillar A).
WORKDAY_PAGE_LIMIT = 20
WORKDAY_PAGE_CAP = 50

_LOCALES = frozenset({
    "en-us", "en-gb", "en-ca", "en-au", "fr-fr", "fr-ca", "de-de", "es-es", "es-us",
    "pt-br", "it-it", "nl-nl", "sv-se", "da-dk", "fi-fi", "nb-no", "pl-pl", "ja-jp",
    "zh-cn", "zh-tw", "ko-kr",
})
_HOST = re.compile(
    r"^(?P<tenant>[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.wd(?P<pod>[0-9]+)\.myworkdayjobs\.com$",
    re.I,
)
_SITE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def _path_segments(url: str) -> List[str]:
    try:
        path = unquote(urlparse(url).path or "")
    except ValueError:
        return []
    return [part for part in path.split("/") if part]


def workday_board(careers_url: str) -> Optional[Tuple[str, str, str]]:
    """(host, tenant, site) from a Workday board URL; None when it is not one.

    Accepts `/{site}` and `/{locale}/{site}` on `{tenant}.wd{n}.myworkdayjobs.com`. Rejects
    `myworkdaysite.com`, job deep links as the sole address, and `/wday/cxs/...` search URLs
    that are not rewritten from a board path (search URLs still need a board `{site}`).
    """
    if not careers_url or not isinstance(careers_url, str):
        return None
    try:
        parts = urlparse(careers_url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    if parts.username or parts.password or parts.query or parts.fragment:
        return None
    if parts.port not in (None, 443):
        return None
    host = _host(careers_url)
    match = _HOST.match(host)
    if not match:
        return None
    tenant = match.group("tenant").lower()
    segments = _path_segments(careers_url)
    if not segments:
        return None
    # Already a CXS path: /wday/cxs/{tenant}/{site}/jobs — take site only when tenants match.
    if (
        len(segments) >= 5
        and segments[0].lower() == "wday"
        and segments[1].lower() == "cxs"
        and segments[2].lower() == tenant
        and segments[4].lower() == "jobs"
        and _SITE.match(segments[3])
    ):
        return host, tenant, segments[3]
    if any(seg.lower() == "job" for seg in segments):
        return None
    site_seg = segments[0]
    if site_seg.lower() in _LOCALES:
        if len(segments) < 2:
            return None
        site_seg = segments[1]
        if len(segments) > 2:
            # Extra path after the site (for example a job slug) is not a board listing.
            return None
    elif len(segments) > 1:
        return None
    if not _SITE.match(site_seg):
        return None
    if site_seg.lower() in {"wday", "cxs", "jobs", "job", "robots.txt"}:
        return None
    return host, tenant, site_seg


def workday_search_url(host: str, tenant: str, site: str) -> str:
    path = f"/wday/cxs/{tenant}/{site}/jobs"
    return urlunparse(("https", host.lower(), path, "", "", ""))


def workday_search_body(*, limit: int, offset: int) -> Dict[str, Any]:
    """The four canonical keys only; ints for limit/offset (fetch policy)."""
    return {
        "limit": int(limit),
        "offset": int(offset),
        "searchText": "",
        "appliedFacets": {},
    }


def workday_request(
    careers_url: str, *, offset: int = 0, limit: int = WORKDAY_PAGE_LIMIT
) -> Optional[Request]:
    """POST Request for the board's job search, or None when the address is not Workday."""
    parsed = workday_board(careers_url)
    if not parsed:
        return None
    host, tenant, site = parsed
    return Request(
        workday_search_url(host, tenant, site),
        method="POST",
        json_body=workday_search_body(limit=limit, offset=offset),
        accept="application/json",
    )


def _apply_url(host: str, site: str, external_path: str) -> Optional[str]:
    """Public job URL: https://{host}/{site}{externalPath}.

    Workday's CXS ``externalPath`` is ``/job/...`` without the board site. Visitors need
    ``/{site}/job/...`` (Nature ``ExternalCareers``, WRI ``WRI``). Paths that already
    begin with ``/{site}/`` are left alone (no double-prefix).
    """
    path = (external_path or "").strip()
    site = (site or "").strip()
    if not path or not site or path.startswith("//") or "://" in path:
        return None
    if not _SITE.match(site):
        return None
    if path[0] != "/":
        path = "/" + path
    site_prefix = f"/{site}"
    path_segments = [part for part in path.split("/") if part]
    if path_segments and path_segments[0].lower() == site.lower():
        prefixed = path
    else:
        prefixed = f"{site_prefix}{path}"
    joined = urljoin(f"https://{host}/", prefixed)
    try:
        parts = urlparse(joined)
    except ValueError:
        return None
    if parts.scheme != "https" or (parts.hostname or "").rstrip(".").lower() != host.lower():
        return None
    if parts.username or parts.password:
        return None
    return urlunparse(("https", host.lower(), parts.path, "", parts.query, ""))


def _reference(item: Dict) -> Optional[str]:
    bullets = item.get("bulletFields")
    if isinstance(bullets, list):
        for bullet in bullets:
            text = str(bullet or "").strip()
            if text:
                return text
    for key in ("jobId", "id", "jobPostingId"):
        value = item.get(key)
        if value is None or isinstance(value, bool):
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def job_from_workday_item(item: Dict, host: str, site: str) -> Optional[Dict]:
    """One candidate from a jobPostings row; None when title or same-host link is missing."""
    if not isinstance(item, dict):
        return None
    title = str(item.get("title") or "").strip()
    path = str(item.get("externalPath") or "").strip()
    if not title or not path:
        return None
    apply_url = _apply_url(host, site, path)
    if not apply_url:
        return None
    job: Dict[str, Any] = {
        "title": title,
        "apply_url": apply_url,
        "record_class": "api",
    }
    place = str(item.get("locationsText") or "").strip()
    if place:
        job["location_raw"] = place
        job["locations"] = [place]
    # Workday list rows usually say "Posted Today" / "Posted 5 Days Ago" — not a calendar day.
    # Keep posted_on only when the field is already an ISO day (never invent from relative text).
    posted_raw = item.get("postedOn")
    if isinstance(posted_raw, str) and posted_raw.strip()[:4].isdigit():
        posted = iso_day(posted_raw)
        if posted:
            job["posted_on"] = posted
    ref = _reference(item)
    if ref:
        job["reference"] = ref
    return job


def jobs_from_workday_page(
    body: str, careers_url: str
) -> Tuple[Optional[List[Dict]], Optional[int], int]:
    """(jobs, total, raw_item_count) from one search response; jobs None when not Workday-shaped."""
    parsed = workday_board(careers_url)
    if not parsed:
        return None, None, 0
    host, _tenant, site = parsed
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return None, None, 0
    if not isinstance(data, dict) or "jobPostings" not in data:
        return None, None, 0
    raw = data.get("jobPostings")
    if not isinstance(raw, list):
        return None, None, 0
    jobs: List[Dict] = []
    seen: set[str] = set()
    for item in raw:
        job = job_from_workday_item(item, host, site) if isinstance(item, dict) else None
        if not job:
            continue
        key = str(job.get("reference") or job.get("apply_url") or "")
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        jobs.append(job)
    return jobs, stated_total(data), len(raw)


def workday_page_report(
    *,
    jobs: List[Dict],
    expected: Optional[int],
    pages: int,
    stop: Optional[str],
    complete: bool,
) -> Dict[str, Any]:
    if complete and expected is not None:
        return complete_catalogue(expected, pages=pages, stop=stop)
    return incomplete(stop or "incomplete", expected=expected, pages=pages)


def looks_like_workday(page: str) -> bool:
    """Weaker than board recognition: Workday search JSON marks for the canary."""
    if not page:
        return False
    lower = page.lower()
    return "jobpostings" in lower or "myworkdayjobs.com" in lower
