"""Cornerstone career-site listing recognition and field mapping.

The listing HTML is a shell. Search pages and detail GETs follow
(cornerstone-reader-plan.md). No network and no database.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"^({_LABEL})\.csod\.com$")
_PATH = re.compile(
    r"^/ux/ats/careersite/([0-9]+)/home(?:/requisition/[0-9]+)?/?$"
)
_CORP = re.compile(r"^[A-Za-z0-9-]+$")
_LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
_DIGITS = re.compile(r"^[0-9]+$")
_ISO_DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_US_DAY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_BLOCK = re.compile(
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|table|section|article|header|footer)(?:\s[^>]*)?/?>",
    re.IGNORECASE,
)
_TAGS = re.compile(r"<[^>]+>")
_CLOUDS = frozenset({"us.api.csod.com", "eu-cdg.api.csod.com"})

PAGE_SIZE = 25
PAGE_CAP = 8
DETAIL_CAP = 40
SEARCH_PATH = "/rec-job-search/external/jobs"


def cornerstone_listing_url(careers_url: str) -> Optional[str]:
    """Rewritten career-site listing URL, or None when this reader does not claim it."""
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
    path = parts.path or ""
    if "/ATS/careersite/" in path or "login" in path.lower():
        return None
    match = _PATH.fullmatch(path)
    if not match:
        return None
    listing = f"https://{host}/ux/ats/careersite/{match.group(1)}/home"
    corp = (parse_qs(parts.query).get("c") or [""])[0]
    if corp and _CORP.fullmatch(corp):
        listing = f"{listing}?c={corp}"
    return listing


def cornerstone_listing_parts(listing_url: str) -> Optional[Tuple[str, str]]:
    """Host and career-site id of a rewritten listing URL."""
    try:
        parts = urlparse(listing_url)
    except ValueError:
        return None
    host = (parts.hostname or "").rstrip(".").lower()
    match = _PATH.fullmatch(parts.path or "")
    if not host or not match or not _HOST.fullmatch(host):
        return None
    return host, match.group(1)


def cornerstone_marks(page: str) -> bool:
    if not page:
        return False
    return "cs-root" in page and "csodPlayerRouteInfo" in page


def _quoted(page: str, key: str) -> str:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*"([^"]*)"', page or "")
    return match.group(1) if match else ""


def _number(page: str, key: str) -> Optional[int]:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*(\d+)', page or "")
    if not match:
        return None
    return int(match.group(1))


def cornerstone_context(page: str) -> Optional[Dict[str, Any]]:
    """Listing context, or None when a required field is missing or unusable."""
    corp = _quoted(page, "corp")
    culture_name = _quoted(page, "cultureName")
    culture_id = _number(page, "cultureID")
    cloud = _quoted(page, "cloud")
    token = _quoted(page, "token")
    cid_match = re.search(r'"cid"\s*:\s*"(\d+)"', page or "")
    cid = int(cid_match.group(1)) if cid_match else None
    if (
        not corp
        or culture_id is None
        or culture_id < 1
        or not culture_name
        or not _LANGUAGE.fullmatch(culture_name)
        or not token
        or cid is None
        or cid < 1
    ):
        return None
    host = cornerstone_cloud(cloud)
    if host is None:
        return None
    return {
        "corp": corp,
        "cultureID": culture_id,
        "cultureName": culture_name,
        "cloud": host,
        "token": token,
        "cid": cid,
    }


def cornerstone_cloud(value: str) -> Optional[str]:
    try:
        parts = urlparse(value or "")
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password:
        return None
    if parts.port not in (None, 443):
        return None
    host = (parts.hostname or "").rstrip(".").lower()
    if host not in _CLOUDS:
        return None
    return host


def cornerstone_search_url(cloud_host: str) -> str:
    return f"https://{cloud_host}{SEARCH_PATH}"


def cornerstone_search_body(context: Dict[str, Any], page_number: int) -> Dict[str, Any]:
    return {
        "careerSiteId": context["cid"],
        "careerSitePageId": context["cid"],
        "pageNumber": page_number,
        "pageSize": PAGE_SIZE,
        "cultureId": context["cultureID"],
        "searchText": "",
        "cultureName": context["cultureName"],
        "states": [],
        "countryCodes": [],
        "cities": [],
        "placeID": "",
        "radius": None,
        "postingsWithinDays": None,
        "customFieldCheckboxKeys": [],
        "customFieldDropdowns": [],
        "customFieldRadios": [],
    }


def cornerstone_headers(context: Dict[str, Any]) -> Dict[str, str]:
    return {
        "Authorization": "Bearer " + context["token"],
        "CSOD-Accept-Language": context["cultureName"],
    }


def cornerstone_detail_url(host: str, req_id: str, culture_id: int) -> str:
    return (
        f"https://{host}/services/x/job-requisition/v2/requisitions/"
        f"{req_id}/jobDetails?cultureId={culture_id}"
    )


def cornerstone_job_ad_url(host: str, cid: int, req_id: str, culture_id: int) -> str:
    return (
        f"https://{host}/Services/API/ATS/CareerSite/{cid}/JobRequisitions/"
        f"{req_id}?useMobileAd=false&cultureId={culture_id}"
    )


def cornerstone_apply_url(host: str, cid: int, req_id: str, corp: str) -> str:
    return (
        f"https://{host}/ux/ats/careersite/{cid}/home/requisition/{req_id}?c={corp}"
    )


def cornerstone_token_headers_allowed(url: str, method: str) -> bool:
    """True only for the approved search POST and the two detail GET shapes."""
    try:
        parts = urlparse(url or "")
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password or parts.fragment:
        return False
    if parts.port not in (None, 443):
        return False
    host = (parts.hostname or "").rstrip(".").lower()
    verb = (method or "GET").upper()
    if verb == "POST":
        return host in _CLOUDS and parts.path == SEARCH_PATH and not parts.query
    if verb != "GET" or not _HOST.fullmatch(host):
        return False
    if re.fullmatch(
        r"/services/x/job-requisition/v2/requisitions/[0-9]+/jobDetails",
        parts.path or "",
    ):
        return bool(re.fullmatch(r"cultureId=[1-9][0-9]*", parts.query or ""))
    if re.fullmatch(
        r"/Services/API/ATS/CareerSite/[0-9]+/JobRequisitions/[0-9]+",
        parts.path or "",
    ):
        return bool(
            re.fullmatch(r"useMobileAd=false&cultureId=[1-9][0-9]*", parts.query or "")
        )
    return False


def cornerstone_probe_allows(request, listing_host: str) -> bool:
    """True only for the page-1 search POST named by a recognised listing."""
    del listing_host
    if (getattr(request, "method", None) or "GET").upper() != "POST":
        return False
    body = getattr(request, "json_body", None)
    if not isinstance(body, dict) or body.get("pageNumber") != 1:
        return False
    return cornerstone_token_headers_allowed(request.url, "POST")


def cornerstone_plain(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text.strip():
        return ""
    spaced = _BLOCK.sub(" ", text)
    stripped = _TAGS.sub(" ", spaced)
    return re.sub(r"\s+", " ", html.unescape(stripped)).strip()


def cornerstone_day(value: Any) -> Optional[str]:
    """Calendar day as published. US M/D/YYYY is the live search format."""
    text = "" if value is None else str(value).strip()
    if not text or text == "-":
        return None
    match = _ISO_DAY.match(text)
    if match:
        return match.group(1)
    match = _US_DAY.fullmatch(text)
    if not match:
        return None
    month, day, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _place(item: Dict[str, Any]) -> str:
    parts = [
        str(item.get(key) or "").strip()
        for key in ("city", "state", "country")
    ]
    return ", ".join(part for part in parts if part)


def cornerstone_places(locations: Any) -> List[str]:
    if not isinstance(locations, list):
        return []
    names: List[str] = []
    for item in locations:
        if not isinstance(item, dict):
            continue
        name = _place(item)
        if name and name not in names:
            names.append(name)
    return names


def cornerstone_detail_places(detail: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    primary = detail.get("primaryLocation")
    if isinstance(primary, dict):
        name = _place(primary)
        if name:
            names.append(name)
    extra = detail.get("additionalLocations")
    if isinstance(extra, list):
        for item in extra:
            if not isinstance(item, dict):
                continue
            name = _place(item)
            if name and name not in names:
                names.append(name)
    return names


def _one_state(items: Any) -> Optional[str]:
    """State from exactly one Cornerstone location, before city/state/country are joined."""
    if not isinstance(items, list):
        return None
    dicts = [item for item in items if isinstance(item, dict)]
    if len(dicts) != 1:
        return None
    text = str(dicts[0].get("state") or "").strip()
    return text or None


def _set_places(job: Dict[str, Any], places: List[str]) -> None:
    if not places:
        return
    job["location_raw"] = "; ".join(places)
    job["locations"] = places


def cornerstone_job_from_row(
    row: Dict[str, Any], host: str, context: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    raw_id = row.get("requisitionId")
    req_id = str(raw_id).strip() if raw_id is not None else ""
    if not _DIGITS.fullmatch(req_id):
        return None
    title = str(row.get("displayJobTitle") or "").strip()
    job: Dict[str, Any] = {
        "title": title,
        "apply_url": cornerstone_apply_url(host, context["cid"], req_id, context["corp"]),
        "reference": req_id,
        "record_class": "api",
        "advert_language": context["cultureName"],
    }
    locations = row.get("locations")
    _set_places(job, cornerstone_places(locations))
    state = _one_state(locations)
    if state:
        job["structured_region"] = state
    posted = cornerstone_day(row.get("postingEffectiveDate"))
    if posted:
        job["posted_on"] = posted
    deadline = cornerstone_day(row.get("postingExpirationDate"))
    if deadline:
        job["deadline"] = deadline
    return job


def cornerstone_description_missing(value: Any) -> bool:
    """True when the detail has no advert text. The captured placeholder is USE HTML."""
    plain = cornerstone_plain(value)
    return not plain or plain == "USE HTML"


def cornerstone_job_ad(body: str) -> str:
    try:
        payload = json.loads(body or "")
    except (TypeError, ValueError):
        return ""
    try:
        advert = payload["data"][0]["items"][0]["fields"]["ad"]
    except (TypeError, KeyError, IndexError):
        return ""
    return cornerstone_plain(advert)


def cornerstone_apply_detail(job: Dict[str, Any], detail: Dict[str, Any]) -> str:
    title = str(detail.get("displayTitle") or "").strip()
    if title:
        job["title"] = title
    if not job.get("location_raw"):
        sources: List[Any] = []
        primary = detail.get("primaryLocation")
        if isinstance(primary, dict):
            sources.append(primary)
        extra = detail.get("additionalLocations")
        if isinstance(extra, list):
            sources.extend(item for item in extra if isinstance(item, dict))
        _set_places(job, cornerstone_detail_places(detail))
        state = _one_state(sources)
        if state:
            job["structured_region"] = state
    description = detail.get("externalDescription")
    if cornerstone_description_missing(description):
        return ""
    return cornerstone_plain(description)


def cornerstone_search_payload(
    body: str,
) -> Tuple[Optional[List[Dict[str, Any]]], Optional[int], str]:
    try:
        payload = json.loads(body or "")
    except (TypeError, ValueError):
        return None, None, "unreadable JSON"
    if not isinstance(payload, dict):
        return None, None, "unreadable JSON"
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("requisitions"), list):
        return None, None, "unreadable JSON"
    rows = [row for row in data["requisitions"] if isinstance(row, dict)]
    total = data.get("totalCount")
    if type(total) is not int:
        return rows, None, ""
    return rows, total, ""


def cornerstone_detail_payload(body: str) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(body or "")
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        return None
    return payload["data"]
