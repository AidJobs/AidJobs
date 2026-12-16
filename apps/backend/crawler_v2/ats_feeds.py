"""Public ATS job-feed URL recognition and field mapping (ledger W-38).

Sources keep their normal board URLs; readers map them to documented GET feeds.
No network and no database.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, unquote, urljoin, urlparse, urlunparse
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from crawler_v2.feed_fields import iso_day

_WORKABLE_HOSTS = frozenset({"apply.workable.com", "www.workable.com", "workable.com"})
_GREENHOUSE_BOARD_HOSTS = frozenset({
    "job-boards.greenhouse.io",
    "boards.greenhouse.io",
    "boards-api.greenhouse.io",
})
_TEAMTAILOR_BLOCKED = frozenset({"www", "app", "api", "career"})
_LEVER_BOARD_HOSTS = {
    "jobs.lever.co": "api.lever.co",
    "jobs.eu.lever.co": "api.eu.lever.co",
}
_PERSONIO_HOST = re.compile(
    r"^([a-z0-9][a-z0-9-]*)\.jobs\.personio\.(com|de)$", re.I
)
_ASHBY_BOARD_HOST = "jobs.ashbyhq.com"
_ASHBY_BLOCKED_SEGMENTS = frozenset({"api", "meeting", "b", "jobs", "app", "www"})
_ASHBY_EMPLOYMENT = {
    "fulltime": "Full-time",
    "parttime": "Part-time",
    "intern": "Intern",
    "contract": "Contract",
    "temporary": "Temporary",
}
_JAZZHR_SUFFIX = ".applytojob.com"
_JAZZHR_BLOCKED_TENANTS = frozenset(
    {
        "www",
        "api",
        "app",
        "apps",
        "cdn",
        "mail",
        "support",
        "help",
        "blog",
        "status",
        "studio",
        "jazzhr",
        "apply",
        "portal",
    }
)
# JazzHR public job ids are short opaque tokens (e.g. AcPZuAA22X).
_JAZZHR_JOB_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_JAZZHR_PAGING = re.compile(
    r"""rel=["']next["']|class=["'][^"']*\bpagination\b|class=["'][^"']*\bpage-item\b"""
    r"""|\bdata-page=|[?&]page=\d+""",
    re.I,
)

_WORKABLE_ACCOUNT = re.compile(
    r"^/(?:api/v1/widget/accounts/|api/accounts/)?([A-Za-z0-9][A-Za-z0-9_-]*)/?$",
    re.I,
)
_GREENHOUSE_TOKEN = re.compile(
    r"^/(?:v1/boards/)?([A-Za-z0-9][A-Za-z0-9_-]*)(?:/jobs(?:/(\d+))?)?/?$",
    re.I,
)
# Lever site tokens may include a dot (e.g. jobs.lever.co/sgff.org).
_LEVER_SITE = re.compile(r"^/([A-Za-z0-9][A-Za-z0-9_.-]*)(?:/.*)?$", re.I)
_REMOTE_STATUS = frozenset({"fully", "remote", "fully_remote", "fully-remote"})


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def _path(url: str) -> str:
    try:
        return unquote(urlparse(url).path or "")
    except ValueError:
        return ""


def workable_account(careers_url: str) -> Optional[str]:
    """Account slug from a Workable board or widget URL; None when it is not Workable."""
    host = _host(careers_url)
    if host not in _WORKABLE_HOSTS and not host.endswith(".workable.com"):
        return None
    match = _WORKABLE_ACCOUNT.match(_path(careers_url))
    if not match:
        return None
    account = match.group(1)
    if account.lower() in {"api", "j", "jobs", "widget", "accounts"}:
        return None
    return account


def workable_feed_url(account: str, *, details: bool = True) -> str:
    path = f"/api/v1/widget/accounts/{account}"
    query = "details=true" if details else ""
    return urlunparse(("https", "apply.workable.com", path, "", query, ""))


def greenhouse_token(careers_url: str) -> Optional[str]:
    """Board token from a Greenhouse board or Job Board API URL; None when it is not one."""
    host = _host(careers_url)
    if host not in _GREENHOUSE_BOARD_HOSTS:
        return None
    match = _GREENHOUSE_TOKEN.match(_path(careers_url))
    if not match:
        return None
    token = match.group(1)
    if token.lower() in {"v1", "boards", "jobs"}:
        return None
    return token


def greenhouse_list_url(token: str, *, content: bool = True) -> str:
    path = f"/v1/boards/{token}/jobs"
    query = "content=true" if content else ""
    return urlunparse(("https", "boards-api.greenhouse.io", path, "", query, ""))


def greenhouse_job_url(token: str, job_id: str | int) -> str:
    path = f"/v1/boards/{token}/jobs/{job_id}"
    return urlunparse(("https", "boards-api.greenhouse.io", path, "", "", ""))


def looks_like_workable(data: Any) -> bool:
    if not isinstance(data, dict) or "jobs" not in data:
        return False
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        return False
    if "name" in data:
        return True
    return any(isinstance(item, dict) and "shortcode" in item for item in jobs)


def looks_like_greenhouse(data: Any) -> bool:
    if not isinstance(data, dict) or "jobs" not in data:
        return False
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        return False
    if isinstance(data.get("meta"), dict):
        return True
    return any(
        isinstance(item, dict)
        and ("absolute_url" in item or "internal_job_id" in item)
        for item in jobs
    )


def jobs_from_workable(data: Dict, account: str) -> List[Dict]:
    """One candidate per shortcode; locations merged; hidden places dropped."""
    grouped: Dict[str, Dict] = {}
    order: List[str] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        shortcode = str(item.get("shortcode") or "").strip()
        title = str(item.get("title") or "").strip()
        if not shortcode or not title:
            continue
        place, published_place = _workable_place_info(item)
        if shortcode not in grouped:
            apply_url = (
                f"https://apply.workable.com/{account}/j/{shortcode}"
            )
            job: Dict[str, Any] = {
                "title": title,
                "apply_url": apply_url,
                "record_class": "api",
                "reference": shortcode,
            }
            employment = str(item.get("employment_type") or "").strip()
            if employment:
                job["employment_type"] = employment
            if item.get("telecommuting") is True:
                job["is_remote"] = True
                if not place:
                    place = "Remote"
            posted = iso_day(item.get("published_on") or item.get("created_at"))
            if posted:
                job["posted_on"] = posted
            description = str(item.get("description") or "").strip()
            if description:
                job["description"] = description
            if place:
                job["location_raw"] = place
                job["locations"] = [place]
            if published_place:
                job["published_place"] = published_place
            region = _workable_structured_region(item)
            if region:
                job["structured_region"] = region
            grouped[shortcode] = job
            order.append(shortcode)
            continue
        if place:
            existing = grouped[shortcode]
            places = list(existing.get("locations") or [])
            if place not in places:
                places.append(place)
                existing["locations"] = places
                existing["location_raw"] = "; ".join(places)
                if len(places) > 1:
                    existing.pop("published_place", None)
                    existing.pop("structured_region", None)
                elif published_place and "published_place" not in existing:
                    existing["published_place"] = published_place
    return [grouped[key] for key in order]


def jobs_from_greenhouse(data: Dict, token: str) -> Tuple[List[Dict], Dict]:
    """Candidates from a Greenhouse list body, plus a completeness report (W-39)."""
    jobs: List[Dict] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        job = _greenhouse_item(item, token)
        if job:
            jobs.append(job)
    report = _greenhouse_report(jobs, data)
    return jobs, report


def greenhouse_posted_on(item: Dict) -> Optional[str]:
    """Employer posting day from first_published only — never updated_at."""
    return iso_day(item.get("first_published"))


def merge_greenhouse_detail(job: Dict, detail: Dict) -> None:
    """Fill posted_on (and missing description) from a single-job body, in place."""
    posted = greenhouse_posted_on(detail)
    if posted and not job.get("posted_on"):
        job["posted_on"] = posted
    if not job.get("description"):
        content = detail.get("content")
        if content:
            text = html.unescape(str(content)).strip()
            if text:
                job["description"] = text
    deadline = iso_day(detail.get("application_deadline"))
    if deadline and not job.get("deadline"):
        job["deadline"] = deadline


def _greenhouse_item(item: Dict, token: str) -> Optional[Dict]:
    title = str(item.get("title") or "").strip()
    if not title:
        return None
    apply_url = str(item.get("absolute_url") or "").strip()
    job_id = item.get("id")
    if not apply_url and job_id not in (None, ""):
        apply_url = f"https://job-boards.greenhouse.io/{token}/jobs/{job_id}"
    if not apply_url:
        return None
    job: Dict[str, Any] = {
        "title": title,
        "apply_url": apply_url,
        "record_class": "api",
    }
    if job_id not in (None, ""):
        job["reference"] = str(job_id)
    location = item.get("location")
    if isinstance(location, dict):
        place = str(location.get("name") or "").strip()
    else:
        place = str(location or "").strip()
    if not place:
        place = _greenhouse_office_place(item)
    if place:
        job["location_raw"] = place
    posted = greenhouse_posted_on(item)
    if posted:
        job["posted_on"] = posted
    content = item.get("content")
    if content:
        text = html.unescape(str(content)).strip()
        if text:
            job["description"] = text
    language = str(item.get("language") or "").strip()
    if language:
        job["advert_language"] = language
    deadline = iso_day(item.get("application_deadline"))
    if deadline:
        job["deadline"] = deadline
    return job


def _greenhouse_office_place(item: Dict) -> str:
    offices = item.get("offices")
    if not isinstance(offices, list):
        return ""
    names: List[str] = []
    for office in offices:
        if not isinstance(office, dict):
            continue
        name = str(office.get("name") or office.get("location") or "").strip()
        if name and name not in names:
            names.append(name)
    return "; ".join(names)


def _greenhouse_report(jobs: List[Dict], data: Dict) -> Dict:
    """Greenhouse list completeness: cover meta.total when present, else closed catalogue (W-39)."""
    from crawler_v2.listing_completeness import (
        closed_catalogue_report,
        incomplete,
        json_has_paging,
    )

    raw_items = [item for item in (data.get("jobs") or []) if isinstance(item, dict)]
    meta = data.get("meta")
    if isinstance(meta, dict):
        total = meta.get("total")
        if isinstance(total, str) and total.isdigit():
            total = int(total)
        if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
            if json_has_paging(data):
                return incomplete("paging not followed", expected=total)
            if len(jobs) >= total:
                return {
                    "pages": 1,
                    "expected": total,
                    "complete": True,
                    "stop": None,
                }
            return incomplete("fewer rows than stated", expected=total)
    return closed_catalogue_report(jobs, data=data, raw_item_count=len(raw_items))


def _workable_place_info(item: Dict) -> Tuple[str, Optional[Dict[str, str]]]:
    entries: List[Tuple[str, str]] = []
    seen: set[str] = set()
    for entry in item.get("locations") or []:
        if not isinstance(entry, dict) or entry.get("hidden") is True:
            continue
        label = _place_label(
            entry.get("city"), entry.get("region"), entry.get("country")
        )
        if label and label not in seen:
            seen.add(label)
            entries.append((label, str(entry.get("city") or "").strip()))
    if entries:
        place = "; ".join(label for label, _ in entries)
        published = (
            {"location": entries[0][0], "locality": entries[0][1]}
            if len(entries) == 1 and entries[0][1]
            else None
        )
        return place, published
    label = _place_label(item.get("city"), item.get("state"), item.get("country"))
    city = str(item.get("city") or "").strip()
    published = {"location": label, "locality": city} if label and city else None
    return label, published


def _workable_place(item: Dict) -> str:
    return _workable_place_info(item)[0]


def _workable_structured_region(item: Dict) -> Optional[str]:
    """Region or state from one Workable place, before city/region/country are joined.

    Several visible places yield nothing: a multi-place job has no single state.
    """
    visible = [
        entry
        for entry in (item.get("locations") or [])
        if isinstance(entry, dict) and entry.get("hidden") is not True
    ]
    if len(visible) > 1:
        return None
    source = visible[0] if len(visible) == 1 else item
    raw = source.get("region")
    if raw in (None, ""):
        raw = source.get("state")
    text = str(raw or "").strip()
    return text or None


def _place_label(*parts: Any) -> str:
    bits = [str(part).strip() for part in parts if part not in (None, "")]
    return ", ".join(bits)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ElementTree.Element, *names: str) -> str:
    wanted = {name.lower() for name in names}
    for child in list(element):
        if _local(child.tag).lower() in wanted:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _epoch_day(value: Any) -> Optional[str]:
    """YYYY-MM-DD from Lever's millisecond epoch, or iso_day for other shapes."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            seconds = float(value)
            if seconds > 1e12:
                seconds /= 1000.0
            return datetime.fromtimestamp(seconds, tz=timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value or "").strip()
    if text.isdigit():
        return _epoch_day(int(text))
    return iso_day(value)


def teamtailor_account(careers_url: str) -> Optional[str]:
    """Subdomain of *.teamtailor.com; None for vendor labels or non-Teamtailor hosts."""
    host = _host(careers_url)
    if not host.endswith(".teamtailor.com"):
        return None
    label = host.split(".", 1)[0]
    if not label or label in _TEAMTAILOR_BLOCKED:
        return None
    return label


def teamtailor_feed_url(account: str) -> str:
    return urlunparse(
        ("https", f"{account}.teamtailor.com", "/jobs.rss", "", "", "")
    )


def teamtailor_request_url(careers_url: str) -> Optional[str]:
    """Canonical jobs.rss URL for a Teamtailor board (https, no query)."""
    account = teamtailor_account(careers_url)
    if not account:
        return None
    return teamtailor_feed_url(account)


def lever_site(careers_url: str) -> Optional[Tuple[str, str]]:
    """(site, api_host) from jobs.lever.co/{site} or the EU board; None when not Lever."""
    host = _host(careers_url)
    api_host = _LEVER_BOARD_HOSTS.get(host)
    if not api_host:
        return None
    match = _LEVER_SITE.match(_path(careers_url))
    if not match:
        return None
    site = match.group(1)
    if site.lower() in {"v0", "postings"}:
        return None
    return site, api_host


def lever_feed_url(site: str, api_host: str = "api.lever.co") -> str:
    return urlunparse(
        ("https", api_host, f"/v0/postings/{site}", "", "mode=json", "")
    )


def personio_account(careers_url: str) -> Optional[Tuple[str, str]]:
    """(account, tld) from {account}.jobs.personio.{com|de}; None when not Personio."""
    host = _host(careers_url)
    match = _PERSONIO_HOST.match(host)
    if not match:
        return None
    return match.group(1), match.group(2).lower()


def personio_feed_url(account: str, tld: str = "com") -> str:
    return urlunparse(
        ("https", f"{account}.jobs.personio.{tld}", "/xml", "", "", "")
    )


def ashby_board(careers_url: str) -> Optional[str]:
    """Board path segment from jobs.ashbyhq.com/{board} (may include %20 / spaces).

    Returns the segment as it should appear in board/job URLs (percent-encoded when
    needed). None when the host is not Ashby or the first path segment is empty/reserved.
    """
    if _host(careers_url) != _ASHBY_BOARD_HOST:
        return None
    try:
        path = urlparse(careers_url).path or ""
    except ValueError:
        return None
    parts = [part for part in path.split("/") if part]
    if not parts:
        return None
    raw = parts[0]
    decoded = unquote(raw).strip()
    if not decoded or decoded.lower() in _ASHBY_BLOCKED_SEGMENTS:
        return None
    # Prefer the URL's own encoding when present; otherwise encode spaces/specials.
    if "%" in raw:
        return raw
    return quote(decoded, safe="")


def ashby_board_url(board: str) -> str:
    return urlunparse(("https", _ASHBY_BOARD_HOST, f"/{board}", "", "", ""))


def ashby_job_url(board: str, job_id: str) -> str:
    return urlunparse(("https", _ASHBY_BOARD_HOST, f"/{board}/{job_id}", "", "", ""))


def jazzhr_tenant(careers_url: str) -> Optional[str]:
    """Tenant slug from `{tenant}.applytojob.com/apply` (listing only).

    None when the host is not a JazzHR apply board, the tenant is reserved, or the path
    is a job-detail URL rather than the listing.
    """
    host = _host(careers_url)
    if not host.endswith(_JAZZHR_SUFFIX):
        return None
    tenant = host[: -len(_JAZZHR_SUFFIX)]
    if not tenant or "." in tenant:
        return None
    if tenant.lower() in _JAZZHR_BLOCKED_TENANTS:
        return None
    parts = [part for part in _path(careers_url).split("/") if part]
    if len(parts) != 1 or parts[0].lower() != "apply":
        return None
    return tenant.lower()


def jazzhr_board_url(tenant: str) -> str:
    return urlunparse(("https", f"{tenant}.applytojob.com", "/apply", "", "", ""))


def jazzhr_job_url(tenant: str, job_id: str, slug: str) -> str:
    path = f"/apply/{job_id}/{slug}".rstrip("/")
    return urlunparse(("https", f"{tenant}.applytojob.com", path, "", "", ""))


def extract_ashby_app_data(html: str) -> Optional[Dict[str, Any]]:
    """Parse window.__appData JSON embedded in an Ashby board HTML page."""
    if not html:
        return None
    marker = "window.__appData = "
    idx = html.find(marker)
    if idx < 0:
        idx = html.find("window.__appData=")
        if idx < 0:
            return None
        start = idx + len("window.__appData=")
    else:
        start = idx + len(marker)
    try:
        data, _ = json.JSONDecoder().raw_decode(html[start:].lstrip())
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def looks_like_ashby(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    job_board = data.get("jobBoard")
    if not isinstance(job_board, dict):
        return False
    postings = job_board.get("jobPostings")
    return isinstance(postings, list)


def looks_like_teamtailor(data: Any) -> bool:
    """True when body is Teamtailor RSS (root rss with item children)."""
    if isinstance(data, ElementTree.Element):
        root = data
    elif isinstance(data, str):
        try:
            root = ElementTree.fromstring(data)
        except ElementTree.ParseError:
            return False
    else:
        return False
    if _local(root.tag).lower() != "rss":
        return False
    return any(_local(el.tag).lower() == "item" for el in root.iter())


def looks_like_lever(data: Any) -> bool:
    if not isinstance(data, list) or not data:
        return False
    return any(
        isinstance(item, dict) and ("hostedUrl" in item or "text" in item)
        for item in data
    )


def looks_like_personio(data: Any) -> bool:
    if isinstance(data, ElementTree.Element):
        root = data
    elif isinstance(data, str):
        try:
            root = ElementTree.fromstring(data)
        except ElementTree.ParseError:
            return False
    else:
        return False
    if _local(root.tag).lower() != "workzag-jobs":
        return False
    return any(_local(el.tag).lower() == "position" for el in root.iter())


def jobs_from_teamtailor(body: str) -> List[Dict]:
    """Candidates from a Teamtailor jobs.rss body. Links are not an admission family."""
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return []
    jobs: List[Dict] = []
    for item in root.iter():
        if _local(item.tag).lower() != "item":
            continue
        title = _child_text(item, "title")
        apply_url = _child_text(item, "link")
        if not title or not apply_url:
            continue
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "api",
        }
        guid = _child_text(item, "guid")
        if guid:
            job["reference"] = guid
        posted = iso_day(_child_text(item, "pubDate"))
        if posted:
            job["posted_on"] = posted
        description = _child_text(item, "description")
        if description:
            job["description"] = html.unescape(description).strip()
        place, published_place = _teamtailor_place_info(item)
        remote = _teamtailor_remote(item)
        if remote and not place:
            place = "Remote"
            job["is_remote"] = True
        elif remote:
            job["is_remote"] = True
        if place:
            places = [part.strip() for part in place.split(";") if part.strip()]
            job["location_raw"] = place
            if places:
                job["locations"] = places
        if published_place and len(job.get("locations") or []) <= 1:
            job["published_place"] = published_place
        jobs.append(job)
    return jobs


def jobs_from_lever(data: List) -> List[Dict]:
    """Candidates from Lever's public postings JSON array."""
    jobs: List[Dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title = str(item.get("text") or "").strip()
        apply_url = str(item.get("hostedUrl") or item.get("applyUrl") or "").strip()
        if not title or not apply_url:
            continue
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "api",
        }
        job_id = item.get("id")
        if job_id not in (None, ""):
            job["reference"] = str(job_id)
        posted = _epoch_day(item.get("createdAt"))
        if posted:
            job["posted_on"] = posted
        description = _lever_description(item)
        if description:
            job["description"] = description
        categories = item.get("categories")
        place = ""
        if isinstance(categories, dict):
            place = str(categories.get("location") or "").strip()
            commitment = str(categories.get("commitment") or "").strip()
            if commitment:
                job["employment_type"] = commitment
        workplace = str(item.get("workplaceType") or "").strip().lower()
        if workplace == "remote":
            job["is_remote"] = True
            if not place:
                place = "Remote"
        if place:
            job["location_raw"] = place
            job["locations"] = [place]
        jobs.append(job)
    return jobs


def jobs_from_ashby(postings: List, board: str) -> List[Dict]:
    """Candidates from Ashby board HTML __appData jobPostings (listing fields only)."""
    jobs: List[Dict] = []
    for item in postings:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        job_id = str(item.get("id") or "").strip()
        if not title or not job_id:
            continue
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": ashby_job_url(board, job_id),
            "record_class": "api",
            "reference": job_id,
        }
        places: List[str] = []
        primary = str(item.get("locationName") or "").strip()
        if primary:
            places.append(primary)
        secondary = item.get("secondaryLocations")
        if isinstance(secondary, list):
            for entry in secondary:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("locationName") or "").strip()
                if name and name not in places:
                    places.append(name)
        workplace = str(item.get("workplaceType") or "").strip().lower()
        if workplace == "remote":
            job["is_remote"] = True
            if not places:
                places = ["Remote"]
        if places:
            job["location_raw"] = "; ".join(places)
            job["locations"] = places
        employment_raw = str(item.get("employmentType") or "").strip()
        if employment_raw:
            mapped = _ASHBY_EMPLOYMENT.get(employment_raw.lower().replace(" ", "").replace("-", ""))
            job["employment_type"] = mapped or employment_raw
        jobs.append(job)
    return jobs


def _jazzhr_clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _jazzhr_slug_title(slug: str) -> str:
    return _jazzhr_clean(unquote(slug or "").replace("-", " "))


def _jazzhr_parse_job_href(
    href: Optional[str], page_url: str, tenant: str
) -> Optional[Tuple[str, str, str]]:
    """Return (apply_url, job_id, slug) for a same-tenant JazzHR job-detail link."""
    raw = (href or "").strip()
    if not raw or raw.startswith("#"):
        return None
    if raw.lower().startswith(("javascript:", "mailto:", "tel:")):
        return None
    absolute = urljoin(page_url, raw)
    parsed = urlparse(absolute)
    host = (parsed.hostname or "").rstrip(".").lower()
    if host != f"{tenant}.applytojob.com":
        return None
    parts = [part for part in unquote(parsed.path or "").split("/") if part]
    if len(parts) != 3 or parts[0].lower() != "apply":
        return None
    job_id, slug = parts[1], parts[2]
    if not _JAZZHR_JOB_ID.fullmatch(job_id):
        return None
    if not slug or slug.lower() in {"apply", "new", "edit"}:
        return None
    return jazzhr_job_url(tenant, job_id, slug), job_id, slug


def _jazzhr_card_location(card) -> Optional[str]:
    """Location text from the map-marker row; ignore department (fa-sitemap)."""
    for entry in card.select("ul.list-inline li"):
        if entry.select_one("i.fa-map-marker") is None:
            continue
        clone = BeautifulSoup(str(entry), "lxml")
        for icon in clone.select("i"):
            icon.decompose()
        text = _jazzhr_clean(clone.get_text(" "))
        return text or None
    return None


def _jazzhr_has_paging(html: str) -> bool:
    return bool(html and _JAZZHR_PAGING.search(html))


def jobs_from_jazzhr(body: str, tenant: str) -> Tuple[List[Dict], int, bool]:
    """Candidates from a JazzHR /apply listing page.

    Returns (jobs, raw_job_link_count, has_paging). Location uses the map-marker row only.
    """
    page_url = jazzhr_board_url(tenant)
    soup = BeautifulSoup(body or "", "lxml")
    jobs: List[Dict] = []
    seen: set[str] = set()
    raw_count = 0
    for card in soup.select("li.list-group-item"):
        anchor = card.select_one("h3.list-group-item-heading a[href]")
        if anchor is None:
            anchor = card.select_one("a[href*='/apply/']")
        if anchor is None:
            continue
        parsed = _jazzhr_parse_job_href(anchor.get("href"), page_url, tenant)
        if parsed is None:
            continue
        apply_url, job_id, slug = parsed
        if job_id in seen:
            continue
        seen.add(job_id)
        raw_count += 1
        title = _jazzhr_clean(anchor.get_text(" ")) or _jazzhr_slug_title(slug)
        if not title:
            continue
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "api",
            "reference": job_id,
        }
        place = _jazzhr_card_location(card)
        if place:
            job["location_raw"] = place
            job["locations"] = [place]
        jobs.append(job)
    return jobs, raw_count, _jazzhr_has_paging(body or "")


def jobs_from_personio(body: str, account: str, tld: str = "com") -> List[Dict]:
    """Candidates from a Personio workzag-jobs XML body."""
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return []
    host = f"{account}.jobs.personio.{tld}"
    jobs: List[Dict] = []
    for position in root.iter():
        if _local(position.tag).lower() != "position":
            continue
        title = _child_text(position, "name")
        job_id = _child_text(position, "id")
        if not title or not job_id:
            continue
        apply_url = f"https://{host}/job/{job_id}"
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "api",
            "reference": job_id,
        }
        place = _personio_place(position)
        if place:
            places = [part.strip() for part in place.split(";") if part.strip()]
            job["location_raw"] = place
            if places:
                job["locations"] = places
        employment = _child_text(position, "employmentType")
        if employment:
            job["employment_type"] = employment
        posted = iso_day(_child_text(position, "createdAt"))
        if posted:
            job["posted_on"] = posted
        description = _personio_description(position)
        if description:
            job["description"] = description
        jobs.append(job)
    return jobs


def _teamtailor_place_info(
    item: ElementTree.Element,
) -> Tuple[str, Optional[Dict[str, str]]]:
    entries: List[Tuple[str, str, str]] = []
    seen: set[str] = set()
    element_cities: List[str] = []
    for el in item.iter():
        if _local(el.tag).lower() != "location":
            continue
        city = _child_text(el, "city")
        country = _child_text(el, "country")
        # Prefer the location's own name; else city, country.
        label = _child_text(el, "name") or _place_label(city, country)
        if not (label or city or country):
            continue
        element_cities.append(city.lower())
        if label and label not in seen:
            seen.add(label)
            entries.append((label, city, _place_label(city, country) or label))
    place = "; ".join(label for label, _, _ in entries)
    distinct_cities = {c for c in element_cities if c}
    all_agree = bool(element_cities) and all(element_cities) and len(distinct_cities) == 1
    published = (
        {"location": entries[0][2], "locality": entries[0][1]}
        if len(entries) == 1 and all_agree and entries[0][1] and entries[0][2]
        else None
    )
    return place, published


def _teamtailor_place(item: ElementTree.Element) -> str:
    return _teamtailor_place_info(item)[0]


def _teamtailor_remote(item: ElementTree.Element) -> bool:
    for el in item.iter():
        if _local(el.tag).lower() != "remotestatus":
            continue
        value = "".join(el.itertext()).strip().lower().replace(" ", "_")
        return value in _REMOTE_STATUS
    return False


def _lever_description(item: Dict) -> str:
    parts: List[str] = []
    for key in ("description", "descriptionPlain"):
        text = str(item.get(key) or "").strip()
        if text:
            parts.append(html.unescape(text))
            break
    lists = item.get("lists")
    if isinstance(lists, list):
        for entry in lists:
            if not isinstance(entry, dict):
                continue
            heading = str(entry.get("text") or "").strip()
            content = str(entry.get("content") or "").strip()
            if heading:
                parts.append(f"<h3>{html.unescape(heading)}</h3>")
            if content:
                parts.append(html.unescape(content))
    additional = str(item.get("additional") or "").strip()
    if additional:
        parts.append(html.unescape(additional))
    return "\n".join(part for part in parts if part).strip()


def _personio_place(position: ElementTree.Element) -> str:
    places: List[str] = []
    office = _child_text(position, "office")
    if office:
        places.append(office)
    for el in position:
        if _local(el.tag).lower() != "additionaloffices":
            continue
        for child in el:
            if _local(child.tag).lower() != "office":
                continue
            name = "".join(child.itertext()).strip()
            if name and name not in places:
                places.append(name)
    return "; ".join(places)


_BREEZY_SUFFIX = ".breezy.hr"
_BREEZY_BLOCKED_TENANTS = frozenset({"www", "assets-cdn", "app", "api", "breezy"})
_BREEZY_TENANT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_BREEZY_JOB_PATH = re.compile(r"^/p/([0-9a-f]{8,})-([^/]+)/?$", re.I)
_BREEZY_REMOTE = frozenset({"remote", "remote-location"})


def breezy_tenant(careers_url: str) -> Optional[str]:
    """Tenant slug from `{tenant}.breezy.hr` board, `/json`, or a `/p/{id}-{slug}` page."""
    host = _host(careers_url)
    if not host.endswith(_BREEZY_SUFFIX):
        return None
    tenant = host[: -len(_BREEZY_SUFFIX)]
    if not tenant or "." in tenant or not _BREEZY_TENANT.fullmatch(tenant):
        return None
    if tenant in _BREEZY_BLOCKED_TENANTS:
        return None
    parts = [part for part in _path(careers_url).split("/") if part]
    if not parts:
        return tenant
    if len(parts) == 1 and parts[0].lower() == "json":
        return tenant
    if len(parts) == 2 and parts[0].lower() == "p" and _BREEZY_JOB_PATH.fullmatch(
        "/" + "/".join(parts)
    ):
        return tenant
    return None


def breezy_json_url(tenant: str) -> str:
    return urlunparse(("https", f"{tenant}.breezy.hr", "/json", "", "", ""))


def _breezy_apply_url(item: Dict[str, Any], tenant: str) -> Optional[str]:
    job_id = str(item.get("id") or "").strip()
    if not job_id:
        return None
    raw = str(item.get("url") or "").strip()
    if raw:
        absolute = urljoin(f"https://{tenant}.breezy.hr/", raw)
        try:
            parsed = urlparse(absolute)
        except ValueError:
            return None
        host = (parsed.hostname or "").rstrip(".").lower()
        if host != f"{tenant}.breezy.hr":
            return None
        path = unquote(parsed.path or "")
        match = _BREEZY_JOB_PATH.fullmatch(path.rstrip("/") or path)
        if match is None:
            match = _BREEZY_JOB_PATH.fullmatch(path)
        if match is None:
            return None
        path_id = match.group(1).lower()
        if path_id != job_id.lower():
            return None
        clean = path.rstrip("/")
        return urlunparse(("https", f"{tenant}.breezy.hr", clean, "", "", ""))
    friendly = str(item.get("friendly_id") or "").strip()
    if not friendly:
        return None
    match = _BREEZY_JOB_PATH.fullmatch("/p/" + friendly.strip("/"))
    if match is None or match.group(1).lower() != job_id.lower():
        return None
    return urlunparse(("https", f"{tenant}.breezy.hr", f"/p/{friendly.strip('/')}", "", "", ""))


def _breezy_place_names(item: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    locations = item.get("locations")
    if isinstance(locations, list):
        for loc in locations:
            if not isinstance(loc, dict):
                continue
            name = str(loc.get("name") or "").strip()
            if name and name not in names:
                names.append(name)
    if names:
        return names
    location = item.get("location")
    if isinstance(location, dict):
        name = str(location.get("name") or "").strip()
        if name:
            names.append(name)
    return names


def _breezy_fully_remote(item: Dict[str, Any]) -> bool:
    entries: List[Dict[str, Any]] = []
    location = item.get("location")
    if isinstance(location, dict):
        entries.append(location)
    locations = item.get("locations")
    if isinstance(locations, list):
        entries.extend(loc for loc in locations if isinstance(loc, dict))
    for loc in entries:
        details = loc.get("remote_details")
        if not isinstance(details, dict):
            continue
        value = str(details.get("value") or "").strip().lower()
        if value in _BREEZY_REMOTE:
            return True
    return False


def jobs_from_breezy(data: List, tenant: str) -> List[Dict]:
    """Candidates from a Breezy public `/json` catalogue array."""
    jobs: List[Dict] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        title = str(item.get("name") or "").strip()
        job_id = str(item.get("id") or "").strip()
        if not title or not job_id or job_id in seen:
            continue
        apply_url = _breezy_apply_url(item, tenant)
        if not apply_url:
            continue
        seen.add(job_id)
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "api",
            "reference": job_id,
        }
        places = _breezy_place_names(item)
        remote = _breezy_fully_remote(item)
        if remote:
            job["is_remote"] = True
            if not places:
                places = ["Remote"]
        if places:
            job["location_raw"] = "; ".join(places)
            job["locations"] = places
        employment = ""
        kind = item.get("type")
        if isinstance(kind, dict):
            employment = str(kind.get("name") or "").strip()
        elif isinstance(kind, str):
            employment = kind.strip()
        if employment:
            job["employment_type"] = employment
        posted = iso_day(item.get("published_date"))
        if posted:
            job["posted_on"] = posted
        salary = item.get("salary")
        if isinstance(salary, str) and salary.strip():
            job["salary_range_text"] = salary.strip()
        jobs.append(job)
    return jobs


def _personio_description(position: ElementTree.Element) -> str:
    parts: List[str] = []
    for el in position.iter():
        if _local(el.tag).lower() != "value":
            continue
        text = "".join(el.itertext()).strip()
        if text:
            parts.append(html.unescape(text))
    return "\n".join(parts).strip()


_TALEO_HOST = re.compile(r"^([a-z0-9]+)\.tbe\.taleo\.net$")
_TALEO_PATH = re.compile(
    r"(/ats/careers/v2/)(jobSearch|searchResults)/?$",
    re.IGNORECASE,
)


def taleo_listing_url(careers_url: str) -> Optional[str]:
    """Business Edition searchResults URL, or None when this reader does not claim the address.

    `jobSearch` is rewritten to `searchResults` on the same host and path prefix.
    `org` and `cws` are required. Static hosts and enterprise careersection addresses stay out.
    """
    raw = html.unescape((careers_url or "").strip())
    if not raw:
        return None
    try:
        parts = urlparse(raw)
    except ValueError:
        return None
    host = (parts.hostname or "").rstrip(".").lower()
    match = _TALEO_HOST.match(host)
    if not match or match.group(1).startswith("static"):
        return None
    path = unquote(parts.path or "")
    path_match = _TALEO_PATH.search(path)
    if not path_match:
        return None
    query = {}
    for item in (parts.query or "").split("&"):
        if not item or "=" not in item:
            continue
        key, value = item.split("=", 1)
        query[key.lower()] = unquote(value)
    org = (query.get("org") or "").strip()
    cws = (query.get("cws") or "").strip()
    if not org or not cws:
        return None
    listing_path = path[: path_match.start()] + path_match.group(1) + "searchResults"
    return urlunparse(
        (
            "https",
            host,
            listing_path,
            "",
            f"org={quote(org, safe='')}&cws={quote(cws, safe='')}",
            "",
        )
    )


def _taleo_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value or "")).strip()


def _taleo_sort_labels(soup: BeautifulSoup) -> List[str]:
    labels: List[tuple[int, str]] = []
    for option in soup.select("option"):
        value = str(option.get("value") or "")
        found = re.search(r"sortColumn=(\d+)", value)
        if not found:
            continue
        labels.append((int(found.group(1)), _taleo_text(option.get_text(" "))))
    labels.sort(key=lambda item: item[0])
    return [label for _, label in labels]


def _taleo_location_index(labels: List[str]) -> Optional[int]:
    """Field index of the location column, or None when the labels do not name one."""
    folded = [label.casefold() for label in labels]
    for name in ("location", "work location", "lieu"):
        if name in folded:
            return folded.index(name) - 1
    return None


def _taleo_stated_total(soup: BeautifulSoup) -> Optional[int]:
    for heading in soup.select("h3"):
        label = _taleo_text(heading.get("aria-label") or heading.get_text(" "))
        if label.casefold() not in {"positions matched", "postes correspondants"}:
            continue
        panel = heading.find_parent(class_="oracletaleocwsv2-totals-callout") or heading.parent
        number = panel.select_one(".oracletaleocwsv2-panel-number") if panel else None
        if number is None:
            continue
        digits = re.sub(r"[^\d]", "", number.get_text(" "))
        if digits:
            return int(digits)
    return None


def _taleo_apply_url(href: str, listing_url: str) -> Optional[str]:
    absolute = urljoin(listing_url, html.unescape(href or "").strip())
    try:
        parts = urlparse(absolute)
    except ValueError:
        return None
    host = (parts.hostname or "").rstrip(".").lower()
    expected = (urlparse(listing_url).hostname or "").rstrip(".").lower()
    if not host or host != expected:
        return None
    if "viewrequisition" not in (parts.path or "").lower():
        return None
    query = {}
    for item in (parts.query or "").split("&"):
        if not item or "=" not in item:
            continue
        key, value = item.split("=", 1)
        query[key.lower()] = unquote(value)
    if not query.get("org") or not query.get("cws") or not query.get("rid"):
        return None
    return absolute


def jobs_from_taleo(body: str, listing_url: str) -> Tuple[List[Dict], Dict]:
    """Candidates and completeness from one Taleo Business Edition listing page."""
    from crawler_v2.listing_completeness import complete_catalogue, incomplete

    soup = BeautifulSoup(body or "", "lxml")
    text = body or ""
    lowered = text.lower()
    marks = (
        "oracletaleocwsv2" in lowered
        or "career center" in lowered
        or "centre de carrières" in lowered
    )
    form = soup.select_one("#TBE_theForm")
    cards = soup.select("h4.oracletaleocwsv2-head-title a.viewJobLink")
    if form is not None and not cards:
        return [], incomplete("search form")
    if not marks and not cards:
        return [], incomplete("not a taleo listing")

    labels = _taleo_sort_labels(soup)
    location_index = _taleo_location_index(labels)
    country_index = None
    province_index = None
    folded = [label.casefold() for label in labels]
    if "search country" in folded:
        country_index = folded.index("search country") - 1
    if "province/territoire" in folded:
        province_index = folded.index("province/territoire") - 1

    jobs: List[Dict] = []
    seen: set[str] = set()
    dropped = False
    for anchor in cards:
        block = anchor.find_parent(class_="oracletaleocwsv2-accordion-head-info") or anchor.parent
        title = _taleo_text(anchor.get_text(" "))
        apply_url = _taleo_apply_url(str(anchor.get("href") or ""), listing_url)
        if not title or not apply_url:
            dropped = True
            continue
        reference = ""
        for item in (urlparse(apply_url).query or "").split("&"):
            if item.lower().startswith("rid="):
                reference = unquote(item.split("=", 1)[1])
        if not reference or reference in seen:
            if reference in seen:
                continue
            dropped = True
            continue
        seen.add(reference)
        if title.casefold() == "general application":
            continue
        fields = [
            _taleo_text(node.get_text(" "))
            for node in block.find_all("div", attrs={"tabindex": "0"}, recursive=False)
        ] if block is not None else []
        job: Dict[str, Any] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "api",
            "reference": reference,
        }
        place = ""
        if location_index is not None and 0 <= location_index < len(fields):
            place = fields[location_index]
        if not place and province_index is not None and 0 <= province_index < len(fields):
            if location_index is not None and labels and "lieu" in folded:
                place = fields[province_index]
        if place:
            job["location_raw"] = place
            job["locations"] = [place]
        if country_index is not None and 0 <= country_index < len(fields):
            if fields[country_index].casefold() == "remote location":
                job["is_remote"] = True
        jobs.append(job)

    card_count = len(cards)
    stated = _taleo_stated_total(soup)
    pager = soup.select_one("a.jscroll-next") is not None
    if dropped:
        return jobs, incomplete("listing row dropped", expected=stated, pages=1)
    if pager:
        return jobs, incomplete("pager not followed", expected=stated, pages=1)
    if stated is not None and stated != card_count:
        stop = (
            "stated total exceeds page 1"
            if stated > card_count
            else "stated total differs from page 1"
        )
        return jobs, incomplete(stop, expected=stated, pages=1)
    if card_count == 0:
        if stated in (None, 0):
            return [], complete_catalogue(0, stop="empty catalogue")
        return [], incomplete("stated total exceeds page 1", expected=stated, pages=1)
    expected = stated if stated is not None else card_count
    return jobs, complete_catalogue(expected, stop="page 1 complete")
