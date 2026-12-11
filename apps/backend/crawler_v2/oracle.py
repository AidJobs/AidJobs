"""Oracle Candidate Experience listing recognition and field mapping.

GET only. No network and no database. The reader asks the crawl for later pages.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"^{_LABEL}\.fa\.{_LABEL}\.oraclecloud\.com$")
_SITE = re.compile(r"^[A-Za-z0-9_]+$")
_LANG = re.compile(r"^[A-Za-z]{2}$")
_ID = re.compile(r"^[0-9]+$")
_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_LANGUAGE = re.compile(r"^[A-Za-z]{2}(?:-[A-Za-z0-9]{2,8})?$")
_PATH = re.compile(
    r"^/hcmUI/CandidateExperience/(?:([A-Za-z]{2})/)?sites/([A-Za-z0-9_]+)(?:/(jobs|requisitions))?/?$"
)
_BLOCK = re.compile(
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|table|section|article|header|footer)(?:\s[^>]*)?/?>",
    re.IGNORECASE,
)
_TAGS = re.compile(r"<[^>]+>")

PAGE_SIZE = 25
PAGE_CAP = 8
DETAIL_CAP = 80
REQUISITION_PATH = "/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
DETAIL_PATH = "/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
_FACETS = (
    "LOCATIONS;WORK_LOCATIONS;WORKPLACE_TYPES;TITLES;CATEGORIES;"
    "ORGANIZATIONS;POSTING_DATES;FLEX_FIELDS"
)


def oracle_listing_url(careers_url: str) -> Optional[str]:
    """Rewritten Candidate Experience listing URL, or None when this reader does not claim it."""
    raw = html.unescape((careers_url or "").strip())
    if not raw:
        return None
    try:
        parts = urlparse(raw)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    host = (parts.hostname or "").rstrip(".").lower()
    if not _HOST.fullmatch(host):
        return None
    match = _PATH.fullmatch(parts.path or "")
    if not match:
        return None
    lang = match.group(1) if match.group(1) and _LANG.fullmatch(match.group(1)) else "en"
    site_path = match.group(2)
    if not _SITE.fullmatch(site_path):
        return None
    return f"https://{host}/hcmUI/CandidateExperience/{lang}/sites/{site_path}/jobs"


def oracle_listing_parts(listing_url: str) -> Optional[Tuple[str, str, str]]:
    """Host, language segment, and site path of a rewritten listing URL."""
    try:
        parts = urlparse(listing_url)
    except ValueError:
        return None
    host = (parts.hostname or "").rstrip(".").lower()
    match = _PATH.fullmatch(parts.path or "")
    if not host or not match or match.group(3) != "jobs":
        return None
    lang = match.group(1) or "en"
    return host, lang, match.group(2)


def oracle_requisition_url(host: str, site_number: str, offset: int) -> str:
    return (
        f"https://{host}{REQUISITION_PATH}"
        "?onlyData=true&expand=requisitionList.secondaryLocations,flexFieldsFacet.values"
        f"&finder=findReqs;siteNumber={site_number},facetsList={_FACETS},"
        f"limit=25,sortBy=POSTING_DATES_DESC,offset={offset}"
    )


def oracle_detail_url(host: str, site_number: str, job_id: str) -> str:
    return (
        f"https://{host}{DETAIL_PATH}"
        f"?expand=all&onlyData=true&finder=ById;Id=%22{job_id}%22,siteNumber={site_number}"
    )


def oracle_apply_url(host: str, lang: str, site_path: str, job_id: str) -> str:
    return (
        f"https://{host}/hcmUI/CandidateExperience/{lang}/sites/{site_path}/job/{job_id}"
    )


def oracle_probe_allows(url: str, host: str) -> bool:
    """True only for the offset-0 requisition GET on the listing host."""
    try:
        parts = urlparse(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password:
        return False
    if parts.port not in (None, 443):
        return False
    if (parts.hostname or "").rstrip(".").lower() != host:
        return False
    if parts.path != REQUISITION_PATH:
        return False
    offsets = []
    for item in (parts.query or "").split("&"):
        if item.startswith("offset="):
            offsets.append(item.split("=", 1)[1])
        if item.startswith("finder=") and "offset=" in item:
            finder = item.split("=", 1)[1]
            for piece in finder.split(","):
                if piece.startswith("offset="):
                    offsets.append(piece.split("=", 1)[1])
    return offsets == ["0"]


def oracle_site_number(page: str) -> Optional[str]:
    soup = BeautifulSoup(page or "", "lxml")
    base = soup.find("base")
    if base is None:
        return None
    value = str(base.get("data-sitenumber") or "").strip()
    if not _SITE.fullmatch(value):
        return None
    return value


def oracle_api_base_ok(page: str, listing_host: str) -> bool:
    soup = BeautifulSoup(page or "", "lxml")
    base = soup.find("base")
    if base is None:
        return False
    raw = str(base.get("data-apibaseurl") or "").strip()
    if not raw:
        return False
    try:
        parts = urlparse(raw)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password:
        return False
    if parts.port not in (None, 443):
        return False
    host = (parts.hostname or "").rstrip(".").lower()
    return bool(host) and host == listing_host


def oracle_plain(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text.strip():
        return ""
    spaced = _BLOCK.sub(" ", text)
    stripped = _TAGS.sub(" ", spaced)
    return re.sub(r"\s+", " ", html.unescape(stripped)).strip()


def oracle_day(value: Any) -> Optional[str]:
    if value is None:
        return None
    match = _DATE.match(str(value).strip())
    if not match:
        return None
    return match.group(1)


def oracle_language(value: Any) -> Optional[str]:
    text = "" if value is None else str(value).strip()
    if _LANGUAGE.fullmatch(text):
        return text
    return None


def _places(row: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    primary = str(row.get("PrimaryLocation") or "").strip()
    if primary:
        names.append(primary)
    secondary = row.get("secondaryLocations")
    if isinstance(secondary, list):
        for item in secondary:
            if not isinstance(item, dict):
                continue
            name = str(item.get("Name") or "").strip()
            if name and name not in names:
                names.append(name)
    return names


def oracle_job_from_listing(
    row: Dict[str, Any], host: str, lang: str, site_path: str
) -> Optional[Dict[str, Any]]:
    job_id = str(row.get("Id") or "").strip()
    title = str(row.get("Title") or "").strip()
    if not _ID.fullmatch(job_id):
        return None
    job: Dict[str, Any] = {
        "title": title,
        "apply_url": oracle_apply_url(host, lang, site_path, job_id),
        "reference": job_id,
        "record_class": "api",
    }
    places = _places(row)
    if places:
        job["location_raw"] = "; ".join(places)
        job["locations"] = places
    workplace = str(row.get("WorkplaceType") or "").strip()
    if workplace.casefold() == "remote":
        job["is_remote"] = True
    posted = oracle_day(row.get("PostedDate"))
    if posted:
        job["posted_on"] = posted
    short = oracle_plain(row.get("ShortDescriptionStr"))
    if short:
        job["description"] = short
    return job


def oracle_apply_detail(job: Dict[str, Any], detail: Dict[str, Any]) -> Dict[str, Any]:
    title = str(detail.get("Title") or "").strip()
    if title:
        job["title"] = title
    places = _places(detail) or (
        [part.strip() for part in str(job.get("location_raw") or "").split(";") if part.strip()]
    )
    if places:
        job["location_raw"] = "; ".join(places)
        job["locations"] = places
    workplace = str(detail.get("WorkplaceType") or "").strip()
    if workplace:
        if workplace.casefold() == "remote":
            job["is_remote"] = True
        else:
            job.pop("is_remote", None)
    posted = oracle_day(detail.get("ExternalPostedStartDate"))
    if posted:
        job["posted_on"] = posted
    deadline = oracle_day(detail.get("ExternalPostedEndDate"))
    if deadline:
        job["deadline"] = deadline
    contract = str(detail.get("ContractType") or "").strip()
    schedule = str(detail.get("JobSchedule") or "").strip()
    if contract:
        job["employment_type"] = contract
    elif schedule:
        job["employment_type"] = schedule
    language = oracle_language(detail.get("ContentLocale"))
    if language:
        job["advert_language"] = language
    parts = [
        oracle_plain(detail.get("ExternalDescriptionStr")),
        oracle_plain(detail.get("ExternalResponsibilitiesStr")),
        oracle_plain(detail.get("ExternalQualificationsStr")),
    ]
    description = "\n\n".join(part for part in parts if part)
    if description:
        job["description"] = description
    return job


def oracle_wrapper(body: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """The single wrapper item, or None with a stop reason."""
    try:
        data = json.loads(body or "")
    except (TypeError, ValueError):
        return None, "unreadable JSON"
    if not isinstance(data, dict):
        return None, "unreadable JSON"
    items = data.get("items")
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        return None, "unreadable JSON"
    return items[0], None


def oracle_rows(wrapper: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    rows = wrapper.get("requisitionList")
    if not isinstance(rows, list):
        return None
    return [row for row in rows if isinstance(row, dict)]


def oracle_total(wrapper: Dict[str, Any]) -> Optional[int]:
    value = wrapper.get("TotalJobsCount")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0:
        return None
    return value


def oracle_offset(wrapper: Dict[str, Any]) -> Optional[int]:
    value = wrapper.get("Offset")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def oracle_detail_item(body: str, job_id: str) -> Optional[Dict[str, Any]]:
    wrapper, reason = oracle_wrapper(body)
    if reason or wrapper is None:
        try:
            data = json.loads(body or "")
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        items = data.get("items")
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            return None
        wrapper = items[0]
    if str(wrapper.get("Id") or "").strip() != job_id:
        return None
    return wrapper
