"""iCIMS plain-page listing reader (growth step 6).

Bound to the known plain-page hosts only (`careers-cwsglobal.icims.com`,
`careers-sos-kd.icims.com`, and `careers-nrdc.icims.com`). Chosen by the parsed jobs table on
an eligible listing URL, never by organisation name. Other iCIMS tenants (including script
shells) stay out until they have their own fixtures and decision.

Fields: the card heading as title, the job link, and Location / Job Locations / Additional
Locations when that card shows them. Deadline and contract type are left unset. Nothing here
makes a request.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from core.extraction_heuristics import normalize_url

# Known plain-page accounts only (CWS/SOS 1 Dec 2026; NRDC host expand 8 Dec 2026).
ELIGIBLE_HOSTS = frozenset({
    "careers-cwsglobal.icims.com",
    "careers-sos-kd.icims.com",
    "careers-nrdc.icims.com",
})

_JOB_PATH = re.compile(r"^/jobs/(\d+)/([^/]+)/job$")
_PAGE_OF = re.compile(r"Page\s+(\d+)\s+of\s+(\d+)\b", re.IGNORECASE)
# NRDC uses "Job Locations"; CWS/SOS use "Location" / "Additional Locations".
_PLACE_LABELS = ("location", "job locations", "additional locations")


@dataclass
class IcimsPage:
    """One plain iCIMS listing page as this reader sees it."""

    # Unique job-shaped links found in the table (including any the reader skipped).
    link_count: int = 0
    jobs: List[Dict] = field(default_factory=list)
    # True when at least one job-shaped link was skipped (empty heading, bad URL, …).
    skipped: bool = False
    # (current, total) from h2.iCIMS_SubHeader_Jobs only; None when absent or unclear.
    page_of: Optional[Tuple[int, int]] = None
    # A real next-page control on this page (not the sort control's pr=0 or an empty paginator).
    has_next: bool = False
    # Absolute next listing URL when has_next; None on the last page or when unclear.
    next_url: Optional[str] = None
    is_plain: bool = False


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def eligible_listing_url(url: str) -> bool:
    """True when the source listing is one of the known hosts at `/jobs/search`."""
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if host not in ELIGIBLE_HOSTS:
        return False
    path = (parsed.path or "").rstrip("/")
    return path == "/jobs/search"


def _same_host(url: str, base_url: str) -> bool:
    one, other = urlparse(url), urlparse(base_url)
    return (
        one.scheme in ("http", "https")
        and (one.hostname or "").lower() == (other.hostname or "").lower()
    )


def _job_url(href: Optional[str], page_url: str) -> Optional[str]:
    href = (href or "").strip()
    if not href or href.startswith("#"):
        return None
    if href.lower().startswith(("javascript:", "mailto:", "tel:")):
        return None
    absolute = urljoin(page_url, href)
    parsed = urlparse(absolute)
    if parsed.query or parsed.fragment:
        return None
    if not _JOB_PATH.match(parsed.path or ""):
        return None
    if not _same_host(absolute, page_url):
        return None
    return normalize_url(absolute)


def _heading_title(anchor) -> Optional[str]:
    heading = anchor.select_one("h3")
    if heading is None:
        return None
    title = _clean(heading.get_text(" "))
    return title or None


def _label_text(node) -> str:
    label = node.select_one(".field-label")
    if label is not None:
        return _clean(label.get_text(" ")).rstrip(":").strip().lower()
    return _clean(node.get_text(" ")).rstrip(":").strip().lower()


def _card_places(card) -> List[Tuple[str, str]]:
    """(label, value) pairs for Location and Additional Locations on this card only."""
    found: List[Tuple[str, str]] = []

    for tag in card.select(".iCIMS_JobHeaderTag"):
        field_node = tag.select_one(".iCIMS_JobHeaderField")
        data_node = tag.select_one(".iCIMS_JobHeaderData")
        if field_node is None or data_node is None:
            continue
        label = _label_text(field_node)
        if label not in _PLACE_LABELS:
            continue
        value = _clean(data_node.get_text(" "))
        if value:
            found.append((label, value))

    for header in card.select(".header"):
        label_node = header.select_one(".field-label")
        if label_node is None:
            continue
        label = _clean(label_node.get_text(" ")).rstrip(":").strip().lower()
        if label not in _PLACE_LABELS:
            continue
        parts: List[str] = []
        for span in header.find_all("span"):
            classes = span.get("class") or []
            if "field-label" in classes:
                continue
            text = _clean(span.get_text(" "))
            if text:
                parts.append(text)
        if parts:
            found.append((label, " ".join(parts)))

    return found


def _location_raw(card) -> Optional[str]:
    places = _card_places(card)
    ordered: List[str] = []
    seen = set()
    for wanted in _PLACE_LABELS:
        for label, value in places:
            if label != wanted or value in seen:
                continue
            seen.add(value)
            ordered.append(value)
    if not ordered:
        return None
    return ", ".join(ordered)


def _page_of(soup: BeautifulSoup) -> Optional[Tuple[int, int]]:
    header = soup.select_one("h2.iCIMS_SubHeader_Jobs")
    if header is None:
        return None
    match = _PAGE_OF.search(_clean(header.get_text(" ")))
    if match is None:
        return None
    current, total = (int(part) for part in match.groups())
    if current < 1 or total < 1:
        return None
    return current, total


def _current_pr(page_url: str, page_of: Optional[Tuple[int, int]]) -> int:
    """0-based iCIMS `pr` for this listing page."""
    for key, value in parse_qsl(urlparse(page_url or "").query, keep_blank_values=True):
        if key == "pr" and value.isdigit():
            return int(value)
    if page_of is not None and page_of[0] >= 1:
        return page_of[0] - 1
    return 0


def _has_real_next(
    soup: BeautifulSoup, page_url: str, page_of: Optional[Tuple[int, int]]
) -> bool:
    """True only when another listing page remains. Sort pr=0 / prior pages are not next."""
    if page_of is not None:
        return page_of[0] < page_of[1]
    current = _current_pr(page_url, page_of)
    if soup.select_one('a[rel="next"][href]') is not None:
        return True
    for link in soup.select(
        ".iCIMS_Paginator a[href], .iCIMS_Paginator_Bottom a[href], "
        ".iCIMS_Paginator_Top a[href], a.iCIMS_PagingText[href]"
    ):
        text = _clean(link.get_text(" ")).lower()
        href = (link.get("href") or "").strip()
        if text in {"next", "›", "»"} or "next" in text:
            return True
        match = re.search(r"[?&]pr=([1-9]\d*)\b", href)
        if match and int(match.group(1)) > current:
            return True
    return False


def _listing_url_with_pr(page_url: str, pr: int) -> Optional[str]:
    """Same /jobs/search host with `pr` set (iCIMS 0-based page index)."""
    if not eligible_listing_url(page_url) or pr < 0:
        return None
    parts = urlparse(page_url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "pr"]
    if pr > 0:
        query.append(("pr", str(pr)))
    return urlunparse(
        (parts.scheme, parts.netloc, parts.path, parts.params, urlencode(query), "")
    )


def _next_listing_url(
    soup: BeautifulSoup, page_url: str, page_of: Optional[Tuple[int, int]]
) -> Optional[str]:
    """Absolute next `/jobs/search` URL, or None on the last page / when unclear."""
    if not _has_real_next(soup, page_url, page_of):
        return None
    current = _current_pr(page_url, page_of)
    for link in soup.select(
        'a[rel="next"][href], .iCIMS_Paginator a[href], .iCIMS_Paginator_Bottom a[href], '
        ".iCIMS_Paginator_Top a[href], a.iCIMS_PagingText[href]"
    ):
        href = (link.get("href") or "").strip()
        if not href:
            continue
        text = _clean(link.get_text(" ")).lower()
        absolute = urljoin(page_url, href)
        if not eligible_listing_url(absolute):
            continue
        match = re.search(r"[?&]pr=(\d+)\b", absolute)
        pr_value = int(match.group(1)) if match else None
        if text in {"next", "›", "»"} or "next" in text:
            if pr_value is None or pr_value > current:
                return normalize_url(absolute) or absolute
        if pr_value is not None and pr_value > current:
            return normalize_url(absolute) or absolute
    if page_of is not None and page_of[0] < page_of[1]:
        # iCIMS: page 1 → pr absent/0; page 2 → pr=1.
        return _listing_url_with_pr(page_url, page_of[0])
    return None


class IcimsPlainListingReader:
    """Reads one plain iCIMS jobs table on an eligible host."""

    name = "icims"

    def get_soup(self, html: str) -> BeautifulSoup:
        return BeautifulSoup(html, "lxml")

    def read_page(self, html: str, page_url: str) -> IcimsPage:
        if not eligible_listing_url(page_url):
            return IcimsPage()
        soup = self.get_soup(html or "")
        table = soup.select_one("ul.iCIMS_JobsTable")
        if table is None:
            return IcimsPage()

        cards = table.find_all("li", class_="iCIMS_JobCardItem", recursive=False)
        if not cards:
            cards = table.select("li.iCIMS_JobCardItem")

        link_paths: set[str] = set()
        jobs: List[Dict] = []
        seen_urls: set[str] = set()
        skipped = False

        for card in cards:
            title_anchors = []
            for anchor in card.select("a.iCIMS_Anchor[href]"):
                apply_url = _job_url(anchor.get("href"), page_url)
                if apply_url is None:
                    continue
                path = urlparse(apply_url).path
                if path in link_paths:
                    continue
                link_paths.add(path)
                if anchor.select_one("h3") is None:
                    skipped = True
                    continue
                title_anchors.append((anchor, apply_url))

            if not title_anchors:
                continue

            anchor, apply_url = title_anchors[0]
            # Extra job-shaped title links on one card: skip them all for this card.
            if len(title_anchors) > 1:
                skipped = True
                continue

            title = _heading_title(anchor)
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
            location = _location_raw(card)
            if location:
                job["location_raw"] = location
            jobs.append(job)

        if not link_paths:
            # Script mentions of the class alone must not claim the page.
            return IcimsPage()

        page_of = _page_of(soup)
        has_next = _has_real_next(soup, page_url, page_of)
        return IcimsPage(
            link_count=len(link_paths),
            jobs=jobs,
            skipped=skipped,
            page_of=page_of,
            has_next=has_next,
            next_url=_next_listing_url(soup, page_url, page_of) if has_next else None,
            is_plain=True,
        )
