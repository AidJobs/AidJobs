"""SuccessFactors career-site listing reader (growth plan, step 6).

Chosen by what the listing page shows, never by its address or the organisation: either job
tiles (`li.job-tile` with `a.jobTitle-link`) or the Career Site Builder table view
(`table.searchResults tr.data-row` with `a.jobTitle-link`). Employers on SuccessFactors'
Career Site Builder render each tile up to three times, once for desktop, tablet and phone;
the reader reads one copy, the first present. Table rows render a desktop and a phone title
link for the same job; the reader takes the desktop link.

Tile fields are read by their visible label (`.section-label`), never by CSS class: employers
reuse the slot classes (ICRC puts Country in `.dept`, Location in `.customfield4` and the
application deadline in `.travel`). Table fields use the desktop cells' semantic spans
(`.jobLocation`, `.jobFacility`, `.jobDate`). A field the page does not show is left out,
never guessed.

The paging walk lives in `crawler_v2/simple_crawler.py`; this module only reads one page and
builds the one GET address the walk may ask for next (the site's own next-page link, its tile
endpoint at the next start row, or the listing URL with `startrow` for table catalogues).
Nothing here makes a request.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from core.extraction_heuristics import normalize_url

_SHOWING = re.compile(
    r"Showing\s+(\d[\d,]*)\s+to\s+(\d[\d,]*)\s+of\s+(\d[\d,]*)\s+Jobs?\b", re.IGNORECASE
)
# Table catalogues write "Results 1 – 25 of 42" (en-dash or hyphen).
_RESULTS = re.compile(
    r"Results\s+(\d[\d,]*)\s*[–—-]\s*(\d[\d,]*)\s+of\s+(\d[\d,]*)", re.IGNORECASE
)
_LABEL_IDS = "#tile-search-results-label, #searchresultslabel"
_INIT_CALL = re.compile(r"j2w\.SearchResults\.init\(\s*\{(.*?)\}\s*\)", re.DOTALL)
_INIT_PAIR = re.compile(r'(\w+)\s*:\s*(?:parseInt\(\s*"(\d+)"\s*\)|"([^"\n]*)")')
_ENDPOINT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*(?:/[A-Za-z0-9_.\-]+)*")
# Query parameters a later tile request keeps from the listing address.
_TILE_KEPT_QUERY = re.compile(r"^(?:q|locationsearch|locale|optionsFacetsDD\w*)$")
# Table listing startrow also keeps the site's own sort controls.
_TABLE_KEPT_QUERY = re.compile(
    r"^(?:q|locationsearch|locale|optionsFacetsDD\w*|sortColumn|sortDirection)$"
)
_SECTIONS = (".sub-section-desktop", ".sub-section-tablet", ".sub-section-mobile")

# Visible labels the reader maps; any other label is not read.
_LABEL_FIELDS = {
    "country": "country",
    "location": "location",
    "city": "city",
    "state": "state",
    "state/province": "state",
    "province": "state",
    "region": "state",
    "state/region": "state",
    "contract type": "contract",
    "employment type": "contract",
    "application deadline": "deadline",
    "closing date": "deadline",
    "deadline": "deadline",
    "apply by": "deadline",
    "posting date": "posted",
    "posted date": "posted",
    "date posted": "posted",
    "posted": "posted",
    "published": "posted",
    "publication date": "posted",
}
# Used only for a field with no label at all: the semantic slot classes, never the reused ones.
_CLASS_FIELDS = {
    "location": "location",
    "country": "country",
    "city": "city",
    "shifttype": "contract",
    "posteddate": "posted",
}
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
            ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
            ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_NUMERIC = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_DAY_MONTH = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?[\s\-]+([A-Za-z]{3,9})\.?,?[\s\-]+(\d{4})", re.IGNORECASE
)
_MONTH_DAY = re.compile(
    r"([A-Za-z]{3,9})\.?[\s\-]+(\d{1,2})(?:st|nd|rd|th)?,?[\s\-]+(\d{4})", re.IGNORECASE
)
_TIME = re.compile(r"\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?(?:\s+[A-Za-z]{2,5})?$")


@dataclass
class TilePage:
    """One page of tiles or table rows (or one tile response) as the reader sees it."""

    # Rows the site served on this page (tile cards, or table data-rows with a title link).
    tiles: int = 0
    jobs: List[Dict] = field(default_factory=list)
    # The stated range from "Showing …" or "Results …", and the stated total.
    shown: Optional[Tuple[int, int, int]] = None
    total: Optional[int] = None
    # The label and the page's own script state a different total.
    total_conflict: bool = False
    # The site's tile endpoint (relative), from the page's own script; None when not stated.
    endpoint: Optional[str] = None
    # The site's own next-page link, when it is on the same site; else None.
    next_url: Optional[str] = None
    # A next-page link that leaves the site: found, but not to be followed.
    next_refused: bool = False
    is_tiles: bool = False
    is_table: bool = False


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def _number(text: str) -> int:
    return int(text.replace(",", ""))


def _same_site(url: str, base_url: str) -> bool:
    one, other = urlparse(url), urlparse(base_url)
    return one.scheme in ("http", "https") and one.netloc.lower() == other.netloc.lower()


def _path(url: str) -> str:
    return urlparse(url).path.rstrip("/")


def _init_config(html: str) -> Dict[str, object]:
    """The page's `j2w.SearchResults.init({...})` settings: strings and whole numbers only."""
    call = _INIT_CALL.search(html or "")
    if call is None:
        return {}
    config: Dict[str, object] = {}
    for name, number, text in _INIT_PAIR.findall(call.group(1)):
        config[name] = int(number) if number else text
    return config


def _shown_range(soup: BeautifulSoup) -> Optional[Tuple[int, int, int]]:
    for label in soup.select(_LABEL_IDS):
        match = _SHOWING.search(_clean(label.get_text(" ")))
        if match:
            return tuple(_number(part) for part in match.groups())
    for label in soup.select(".paginationLabel"):
        match = _RESULTS.search(_clean(label.get_text(" ")))
        if match:
            return tuple(_number(part) for part in match.groups())
    return None


def _apply_url(href: Optional[str], page_url: str) -> Optional[str]:
    """The job address as the general reader stores it (`normalize_url`), or None for a
    link that is not a job on this site."""
    href = (href or "").strip()
    if not href or href.startswith("#"):
        return None
    if href.lower().startswith(("javascript:", "mailto:", "tel:")):
        return None
    url = normalize_url(urljoin(page_url, href))
    if not _same_site(url, page_url) or _path(url) == _path(page_url):
        return None
    return url


def _tile_section(tile):
    """The first present copy of the tile that holds the title link, else the tile itself."""
    for selector in _SECTIONS:
        section = tile.select_one(selector)
        if section is not None and section.select_one("a.jobTitle-link[href]") is not None:
            return section
    return tile


def _label_of(node) -> Optional[str]:
    label = node.select_one(".section-label")
    if label is None:
        return None
    return _clean(label.get_text(" ")).rstrip(":").strip().lower()


def _field_name(node) -> Optional[str]:
    label = _label_of(node)
    if label is not None:
        return _LABEL_FIELDS.get(label)
    for css in node.get("class") or []:
        if css in _CLASS_FIELDS:
            return _CLASS_FIELDS[css]
    return None


def _tile_fields(section) -> Dict[str, str]:
    """The first value of each mapped field in one tile copy (its own `div` after the label)."""
    values: Dict[str, str] = {}
    for node in section.select(".section-field"):
        name = _field_name(node)
        if name is None or name in values:
            continue
        box = node.find("div", recursive=False)
        text = _clean(box.get_text(" ")) if box is not None else ""
        if text:
            values[name] = text
    return values


def _table_title_link(row):
    """The desktop title link for one table row, else None when the row is ambiguous."""
    desktop = row.select("td.colTitle span.jobTitle.hidden-phone a.jobTitle-link[href]")
    if len(desktop) == 1:
        return desktop[0]
    # Phone-only rows are rare; take a single title link only when every link shares one href.
    links = row.select("a.jobTitle-link[href]")
    if not links:
        return None
    hrefs = {(link.get("href") or "").strip() for link in links}
    if len(hrefs) != 1:
        return None
    return links[0]


def _table_fields(row) -> Dict[str, str]:
    """Desktop table cells only: location, region/facility, posting date."""
    values: Dict[str, str] = {}
    location = row.select_one("td.colLocation span.jobLocation")
    if location is not None:
        text = _clean(location.get_text(" "))
        if text:
            values["location"] = text
    facility = row.select_one("td.colFacility span.jobFacility")
    if facility is not None and "location" not in values:
        text = _clean(facility.get_text(" "))
        if text:
            values["location"] = text
    posted = row.select_one("td.colDate span.jobDate")
    if posted is not None:
        text = _clean(posted.get_text(" "))
        if text:
            values["posted"] = text
    return values


def _contains_word(part: str, other: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(part) + r"(?!\w)", other, re.IGNORECASE) is not None


def _place(values: Dict[str, str]) -> str:
    """The place as one line for the location reader: city, location, state, country, each
    kept once. A part that repeats another, or sits inside it ("Geneva" in "Geneva (GVA)"), is
    left out. "Geneva (GVA)" + "Afghanistan" gives "Geneva (GVA), Afghanistan"."""
    parts = [values[name] for name in ("city", "location", "state", "country") if values.get(name)]
    kept: List[str] = []
    for index, part in enumerate(parts):
        lowered = part.lower()
        repeated = any(other.lower() == lowered for other in parts[:index])
        inside = any(
            other.lower() != lowered and _contains_word(part, other)
            for other in parts
        )
        if not repeated and not inside:
            kept.append(part)
    return ", ".join(kept)


def _day(year: int, month: Optional[int], day: int) -> Optional[str]:
    if month is None:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_day(text: str) -> Optional[str]:
    """A day the page writes as YYYY-MM-DD, as day-month-year (DD/MM/YYYY, DD.MM.YYYY,
    DD-MM-YYYY, the crawler's convention), as 12 Dec 2026 or Dec 12, 2026, with an optional
    time after it. A numeric date is read as month-day-year only when its second part cannot be
    a month. Anything else, or a day that does not exist, is None."""
    text = _TIME.sub("", _clean(text or ""))
    if not text:
        return None
    match = _ISO.fullmatch(text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        return _day(year, month, day)
    match = _NUMERIC.fullmatch(text)
    if match:
        first, second, year = (int(part) for part in match.groups())
        if second > 12 and first <= 12:
            return _day(year, first, second)
        return _day(year, second, first)
    match = _DAY_MONTH.fullmatch(text)
    if match:
        day, name, year = match.groups()
        return _day(int(year), _MONTHS.get(name.lower()), int(day))
    match = _MONTH_DAY.fullmatch(text)
    if match:
        name, day, year = match.groups()
        return _day(int(year), _MONTHS.get(name.lower()), int(day))
    return None


def tile_endpoint_url(endpoint: Optional[str], listing_url: str, start_row: int) -> Optional[str]:
    """The site's tile endpoint at one start row, GET only, on the listing's own host.

    The endpoint must be a plain relative path (letters, digits, dots, dashes, slashes; no
    scheme, host, query, or `..`). The listing's search and filter parameters are kept; nothing
    else is. None when the endpoint is missing, unsafe, or resolves off the listing's host.
    """
    if not endpoint or not _ENDPOINT.fullmatch(endpoint) or ".." in endpoint.split("/"):
        return None
    target = urlparse(urljoin(listing_url, endpoint))
    base = urlparse(listing_url)
    if not base.hostname or target.scheme not in ("http", "https"):
        return None
    if (target.hostname or "").lower() != base.hostname.lower():
        return None
    kept = [
        (name, value)
        for name, value in parse_qsl(base.query, keep_blank_values=True)
        if _TILE_KEPT_QUERY.fullmatch(name)
    ]
    kept.append(("startrow", str(start_row)))
    return urlunparse(target._replace(query=urlencode(kept), fragment=""))


def listing_startrow_url(listing_url: str, start_row: int) -> Optional[str]:
    """The listing's own search path at one start row, GET only (table-view paging fallback).

    Keeps the listing's search, filter, and sort parameters. None when the listing has no host.
    """
    base = urlparse(listing_url)
    if not base.hostname or base.scheme not in ("http", "https"):
        return None
    kept = [
        (name, value)
        for name, value in parse_qsl(base.query, keep_blank_values=True)
        if _TABLE_KEPT_QUERY.fullmatch(name)
    ]
    kept.append(("startrow", str(start_row)))
    return urlunparse(base._replace(query=urlencode(kept), fragment=""))


class SuccessFactorsListingReader:
    """Reads the tiles or table rows, the stated total, and the paging links of one listing."""

    name = "successfactors"

    def get_soup(self, html: str) -> BeautifulSoup:
        return BeautifulSoup(html, "lxml")

    def read_page(self, html: str, page_url: str) -> TilePage:
        soup = self.get_soup(html)
        tiles = [
            tile for tile in soup.select("li.job-tile")
            if tile.select_one("a.jobTitle-link[href]") is not None
        ]
        if tiles:
            return self._read_tiles(soup, html, page_url, tiles)
        rows = [
            row for row in soup.select("table.searchResults tr.data-row")
            if _table_title_link(row) is not None
        ]
        if rows:
            return self._read_table(soup, html, page_url, rows)
        return TilePage()

    def _read_tiles(self, soup, html: str, page_url: str, tiles) -> TilePage:
        page = TilePage(tiles=len(tiles), is_tiles=True)
        seen = set()
        for tile in tiles:
            section = _tile_section(tile)
            links = section.select("a.jobTitle-link[href]")
            if len(links) != 1:
                continue  # an ambiguous card is not read, never guessed
            apply_url = _apply_url(links[0].get("href"), page_url)
            title = _clean(links[0].get_text(" "))
            if apply_url is None or not title or apply_url in seen:
                continue
            seen.add(apply_url)
            page.jobs.append(self._job(title, apply_url, _tile_fields(section)))
        self._fill_totals_and_paging(page, soup, html, page_url)
        return page

    def _read_table(self, soup, html: str, page_url: str, rows) -> TilePage:
        page = TilePage(tiles=len(rows), is_table=True)
        seen = set()
        for row in rows:
            link = _table_title_link(row)
            if link is None:
                continue
            apply_url = _apply_url(link.get("href"), page_url)
            title = _clean(link.get_text(" "))
            if apply_url is None or not title or apply_url in seen:
                continue
            seen.add(apply_url)
            page.jobs.append(self._job(title, apply_url, _table_fields(row)))
        self._fill_totals_and_paging(page, soup, html, page_url)
        # Table catalogues page with listing ?startrow=; never the tile fragment endpoint.
        page.endpoint = None
        return page

    def _fill_totals_and_paging(
        self, page: TilePage, soup: BeautifulSoup, html: str, page_url: str
    ) -> None:
        page.shown = _shown_range(soup)
        config = _init_config(html) if html else {}
        script_total = config.get("jobRecordsFound")
        label_total = page.shown[2] if page.shown else None
        if (
            isinstance(script_total, int)
            and label_total is not None
            and script_total != label_total
        ):
            page.total_conflict = True
        if label_total is not None:
            page.total = label_total
        elif isinstance(script_total, int):
            page.total = script_total
        endpoint = config.get("apiEndpoint")
        page.endpoint = endpoint if isinstance(endpoint, str) and endpoint else None
        page.next_url, page.next_refused = self._next_link(soup, page_url)

    @staticmethod
    def _job(title: str, apply_url: str, values: Dict[str, str]) -> Dict:
        job: Dict[str, object] = {
            "title": title,
            "apply_url": apply_url,
            "record_class": "reader_card",
        }
        location = _place(values)
        if location:
            job["location_raw"] = location
        city = (values.get("city") or "").strip()
        if location and city and not any(sep in location for sep in ";/|"):
            job["published_place"] = {"location": location, "locality": city}
        if values.get("contract"):
            job["employment_type"] = values["contract"]
        deadline = parse_day(values.get("deadline", ""))
        if deadline:
            job["deadline"] = deadline
        posted = parse_day(values.get("posted", ""))
        if posted:
            job["posted_on"] = posted
        return job

    @staticmethod
    def _next_link(soup: BeautifulSoup, page_url: str) -> Tuple[Optional[str], bool]:
        link = soup.select_one(
            'a[rel="next"][href], a.paginationItemNext[href], li.next:not(.disabled) a[href]'
        )
        href = (link.get("href") or "").strip() if link is not None else ""
        # A script or empty control is not a link: try the table pager's numbered page next.
        if (
            link is None
            or not href
            or href.startswith("#")
            or href.lower().startswith(("javascript:", "mailto:"))
        ):
            link = SuccessFactorsListingReader._table_next_link(soup)
            if link is None:
                return None, False
            href = (link.get("href") or "").strip()
            if (
                not href
                or href.startswith("#")
                or href.lower().startswith(("javascript:", "mailto:"))
            ):
                return None, False
        target = urljoin(page_url, href)
        if not _same_site(target, page_url):
            return None, True
        return target, False

    @staticmethod
    def _table_next_link(soup: BeautifulSoup):
        """The next numbered page after `.current-page` in a table pager (not Last alone)."""
        for pager in soup.select("ul.pagination"):
            current = pager.select_one("a.current-page")
            if current is None:
                continue
            following = False
            last = None
            for anchor in pager.select("a[href]"):
                classes = set(anchor.get("class") or [])
                if "current-page" in classes:
                    following = True
                    continue
                if not following:
                    continue
                if "paginationItemFirst" in classes:
                    continue
                if "paginationItemLast" in classes:
                    # Prefer a numbered page when both exist; Last alone is fine on 2-page boards.
                    last = anchor
                    continue
                return anchor
            if last is not None:
                return last
        return None
