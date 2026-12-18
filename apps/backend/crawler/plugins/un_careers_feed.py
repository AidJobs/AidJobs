"""The UN careers site's job feed: pure parsing, no network, no database (growth plan step 6, W-41).

The feed at careers.un.org/jobfeed is RSS 2.0. Each item states its facts in the description as
"Label : value <br>" lines. The dates are New York calendar days written month first
(MM/DD/YYYY), which the shared feed parser reads day first (12 November reads as 11 December),
so this module reads them itself. Duty stations keep their hyphens (PORT-AU-PRINCE), which the
shared parser cuts to PORT.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

from contracts.feed_parse import parse_feed_body

UN_FEED_HOST = "careers.un.org"
UN_FEED_PATH = "/jobfeed"

_DUTY_STATION = re.compile(r"Duty\s+Station\s*:\s*([^<\r\n]+)", re.IGNORECASE)
_DEADLINE = re.compile(r"Deadline\s*:\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.IGNORECASE)
_POSTED = re.compile(r"Posted\s+Date\s*:\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.IGNORECASE)


def is_un_careers_feed(url: str) -> bool:
    """True only for the UN careers site's job feed address (https, careers.un.org/jobfeed)."""
    try:
        parsed = urlparse((url or "").strip())
        port = parsed.port
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/").lower()
    return (
        parsed.scheme == "https"
        and port in (None, 443)
        and host == UN_FEED_HOST
        and path == UN_FEED_PATH
    )


def _clean(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def month_first_day(match: "re.Match[str]") -> Optional[str]:
    """ISO calendar day from a MM/DD/YYYY match, or None when it names no real day."""
    month, day, year = (int(group) for group in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def job_from_un_entry(entry: Any, base_url: str) -> Optional[Dict]:
    """One feed item as a candidate, or None without a title and apply link.

    The deadline and posted date come only from this module's month-first reading; a date that
    names no real day is left out, so admission rejects an item with no deadline.
    """
    title = _clean(entry.get("title"))
    link = _clean(entry.get("link"))
    if not title or not link:
        return None
    description = _clean(entry.get("description") or entry.get("summary")) or ""
    job: Dict[str, Any] = {
        "title": title,
        "apply_url": urljoin(base_url, link),
        "record_class": "rss",
    }
    if description:
        job["description"] = description
    station = _DUTY_STATION.search(description)
    if station and station.group(1).strip():
        job["location_raw"] = station.group(1).strip()
    deadline = _DEADLINE.search(description)
    deadline_day = month_first_day(deadline) if deadline else None
    if deadline_day:
        job["deadline"] = deadline_day
    posted = _POSTED.search(description)
    posted_day = month_first_day(posted) if posted else None
    if posted_day:
        job["posted_on"] = posted_day
    return job


def un_feed_jobs(body: str, careers_url: str) -> List[Dict]:
    """Every item of the feed as a candidate (an HTML page has no items and gives none)."""
    feed = parse_feed_body(body)
    jobs = []
    for entry in getattr(feed, "entries", None) or []:
        job = job_from_un_entry(entry, careers_url or "")
        if job:
            jobs.append(job)
    return jobs
