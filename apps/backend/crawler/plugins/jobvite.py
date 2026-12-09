"""Jobvite public board listing reader (growth step 6, GET-only).

Bound to `jobs.jobvite.com` and allowlisted accounts only (`prosperglobal`,
`earthjustice`). Chosen by same-account `/{account}/job/{id}` vacancy links with a
title, never by organisation name. Expanding the allowlist needs its own confirmed
cool-down.

Supports both Jobvite listing DOM shapes: Prosper-style `div.jv-job-list` cards and
Earthjustice-style `table.jv-job-list` rows.

Fields: card title, absolute job URL, and location text when the card shows a place
(not a "N Locations" meta count). Deadline / description left unset on the listing.
Nothing here makes a request.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from core.extraction_heuristics import normalize_url

JOBVITE_HOST = "jobs.jobvite.com"
# Prosper Global + Earthjustice (CA wave 3; jobvite-reader-plan.md §1.1 / §8).
ELIGIBLE_ACCOUNTS = frozenset({"prosperglobal", "earthjustice"})

_ACCOUNT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$", re.IGNORECASE)
_JOB_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_LISTING_PATHS = frozenset({"", "job", "jobs", "search"})
_STATED_TOTAL = re.compile(
    r"(?:showing|displaying)\s+\d+\s*[-–]\s*\d+\s+of\s+(\d[\d,]*)"
    r"|\b(\d[\d,]*)\s+of\s+(\d[\d,]*)\s+(?:jobs?|results?|openings?)\b"
    r"|\bof\s+(\d[\d,]*)\s+(?:jobs?|results?|openings?)\b",
    re.IGNORECASE,
)
_META_LOCATION = re.compile(r"^\d+\s+locations?$", re.IGNORECASE)


@dataclass
class JobvitePage:
    """One Jobvite listing page as this reader sees it."""

    link_count: int = 0
    jobs: List[Dict] = field(default_factory=list)
    skipped: bool = False
    stated_total: Optional[int] = None
    has_next: bool = False
    is_board: bool = False
    account: str = ""


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def _account_from_url(url: str) -> Optional[str]:
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https"):
        return None
    if (parsed.hostname or "").lower() != JOBVITE_HOST:
        return None
    parts = [p for p in (parsed.path or "").split("/") if p]
    if not parts:
        return None
    account = parts[0].lower()
    if account.endswith("-internal"):
        return None
    if not _ACCOUNT.fullmatch(account):
        return None
    return account


def eligible_listing_url(url: str) -> bool:
    """True for jobs.jobvite.com/{allowlisted account} listing path shapes only."""
    account = _account_from_url(url)
    if account is None or account not in ELIGIBLE_ACCOUNTS:
        return False
    parsed = urlparse(url or "")
    parts = [p for p in (parsed.path or "").split("/") if p]
    # /{account} or /{account}/ or /{account}/job|/jobs|/search — not /{account}/job/{id}.
    if len(parts) == 1:
        return True
    if len(parts) == 2 and parts[1].lower() in _LISTING_PATHS - {""}:
        return True
    return False


def _same_host(url: str, base_url: str) -> bool:
    one, other = urlparse(url), urlparse(base_url)
    return (
        one.scheme in ("http", "https")
        and (one.hostname or "").lower() == (other.hostname or "").lower()
    )


def _canonical_job_url(href: Optional[str], page_url: str, account: str) -> Optional[str]:
    href = (href or "").strip()
    if not href or href.startswith("#"):
        return None
    if href.lower().startswith(("javascript:", "mailto:", "tel:")):
        return None
    absolute = urljoin(page_url, href)
    parsed = urlparse(absolute)
    if not _same_host(absolute, page_url):
        return None
    if (parsed.hostname or "").lower() != JOBVITE_HOST:
        return None
    parts = [p for p in (parsed.path or "").split("/") if p]
    # Strip a trailing /apply when present.
    if len(parts) == 4 and parts[3].lower() == "apply":
        parts = parts[:3]
    if len(parts) != 3:
        return None
    if parts[0].lower() != account.lower():
        return None
    if parts[1].lower() != "job":
        return None
    if not _JOB_ID.fullmatch(parts[2]):
        return None
    clean = urlunparse(
        (parsed.scheme, parsed.netloc, "/" + "/".join(parts), "", "", "")
    )
    return normalize_url(clean)


def _location_raw(anchor) -> Optional[str]:
    node = anchor.select_one(".jv-job-list-location")
    if node is None:
        # Table layout: location is a sibling td on the same row.
        row = anchor.find_parent("tr")
        if row is not None:
            node = row.select_one("td.jv-job-list-location")
    if node is None:
        return None
    # Drop "N Locations" meta chrome; keep only place text (do not mutate the tree).
    if node.select_one(".jv-meta") is not None:
        parts: List[str] = []
        for child in node.children:
            if getattr(child, "name", None) is None:
                text = _clean(str(child))
            elif "jv-meta" in (child.get("class") or []):
                continue
            else:
                text = _clean(child.get_text(" "))
            if text:
                parts.append(text)
        text = _clean(" ".join(parts))
    else:
        text = _clean(node.get_text(" "))
    if not text or _META_LOCATION.fullmatch(text):
        return None
    return text


def _row_title(anchor) -> Optional[str]:
    name = anchor.select_one(".jv-job-list-name")
    if name is not None:
        title = _clean(name.get_text(" "))
        return title or None
    # Fall back to the link's own text without the location segment.
    clone = BeautifulSoup(str(anchor), "lxml")
    root = clone.find("a") or clone
    for loc in root.select(".jv-job-list-location"):
        loc.decompose()
    title = _clean(root.get_text(" "))
    return title or None


def _stated_total(soup: BeautifulSoup) -> Optional[int]:
    text = _clean(soup.get_text(" "))
    match = _STATED_TOTAL.search(text)
    if match is None:
        return None
    raw = next((g for g in match.groups() if g), None)
    if raw is None:
        return None
    # Prefer the right-hand "of N" group when several capture groups match.
    groups = [g for g in match.groups() if g]
    raw = groups[-1]
    try:
        total = int(raw.replace(",", ""))
    except ValueError:
        return None
    return total if total >= 1 else None


def _has_next(soup: BeautifulSoup, page_url: str, account: str) -> bool:
    """True when a later catalogue page is clearly offered (search?p= or next control)."""
    del page_url
    for link in soup.select("a[href]"):
        href = (link.get("href") or "").strip().lower()
        text = _clean(link.get_text(" ")).lower()
        if re.search(r"[?&]p=([1-9]\d*)\b", href) and f"/{account.lower()}/search" in (
            urlparse(urljoin("https://jobs.jobvite.com/", href)).path.lower()
        ):
            return True
        if text in {"next", "›", "»"} or text.startswith("next "):
            if f"/{account.lower()}/" in href or "search" in href:
                return True
    lower = str(soup).lower()
    if "jv-pagination" in lower and re.search(r"[?&]p=[1-9]", lower):
        return True
    return False


class JobviteListingReader:
    """Reads one Jobvite public board listing on an allowlisted account."""

    name = "jobvite"

    def get_soup(self, html: str) -> BeautifulSoup:
        return BeautifulSoup(html, "lxml")

    def read_page(self, html: str, page_url: str) -> JobvitePage:
        if not eligible_listing_url(page_url):
            return JobvitePage()
        account = _account_from_url(page_url) or ""
        soup = self.get_soup(html or "")
        # Prosper uses div.jv-job-list; Earthjustice uses table.jv-job-list.
        lists = soup.select(".jv-job-list")
        if not lists:
            return JobvitePage()

        link_paths: set[str] = set()
        jobs: List[Dict] = []
        seen_urls: set[str] = set()
        skipped = False

        for board in lists:
            for anchor in board.select("a[href]"):
                apply_url = _canonical_job_url(anchor.get("href"), page_url, account)
                if apply_url is None:
                    continue
                path = urlparse(apply_url).path
                if path in link_paths:
                    continue
                link_paths.add(path)
                title = _row_title(anchor)
                if not title:
                    skipped = True
                    continue
                if apply_url in seen_urls:
                    continue
                seen_urls.add(apply_url)
                job: Dict[str, object] = {
                    "title": title,
                    "apply_url": apply_url,
                    "record_class": "reader_card",
                }
                location = _location_raw(anchor)
                if location:
                    job["location_raw"] = location
                jobs.append(job)

        if not link_paths:
            return JobvitePage()

        return JobvitePage(
            link_count=len(link_paths),
            jobs=jobs,
            skipped=skipped,
            stated_total=_stated_total(soup),
            has_next=_has_next(soup, page_url, account),
            is_board=True,
            account=account,
        )
