"""The readers of a listing, in the order they are tried (ledger W-35, W-38).

HTML: chosen by what the fetched page shows, never by organisation name: the PageUp career-site
reader, then the "Sites" engine reader, then the SuccessFactors tile/table reader, then the iCIMS
plain-page reader (bound to two known hosts; the page is claimed only when its jobs table has
job links), then the Jobvite board reader (jobs.jobvite.com, allowlisted accounts; claimed only
when same-account job links have titles), then the general rule-based reader. A reader that fails
or reads no rows passes the page to the next; the general reader's own failure fails the crawl.

RSS and API (pull request 3b): one feed reader and one generic JSON reader. Each turns the first
response into field-contract candidates. Completeness (W-39): named closed catalogues
(Workable, Greenhouse, Lever, Personio) report when the body is the full board; generic RSS,
Teamtailor RSS, and JSON without a stated total report incomplete; general HTML reports only
on positive full-catalogue evidence.

Public ATS feeds (W-38): Workable, Greenhouse, Teamtailor, Lever and Personio, recognised from
the source's board address via `first_request` (contract §10 amendment), before the generic JSON
reader. Teamtailor RSS and Personio XML are parsed here on the API path so board→feed rewrite
works (the RSS crawler does not call `resolve_feed_request`).

Workday (growth plan step 6): recognised from a `*.myworkdayjobs.com` board URL; `first_request`
is the one approved search POST (contract §9). Paging uses offset POSTs through `fetch`.

BambooHR (growth plan step 6): recognised from allowlisted `{tenant}.bamboohr.com/careers`;
`first_request` is GET `/careers/list` with JSON Accept (no §9). No shared host-group budget in
the first reader (per-tenant hosts).

The UN careers site's job feed (W-41 part 1) is recognised by its address in the RSS path, ahead
of the generic RSS reader; its dates are read month first, as the site writes them.

The HTML adapters call the crawler's own methods, looked up when they run, so the paging walks
stay where they are (contract §11) and a test that replaces one of those methods still reaches it.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
from typing import Dict, List, Optional, Tuple

from contracts.admission import page_verdicts
from contracts.feed_parse import parse_feed_body
from contracts.outbound import POLITENESS_STOPS
from contracts.persist import observation_link
from contracts.reader import Fetch, ListingResult, Reader, Request, Response
from crawler.plugins.bamboohr import (
    careers_list_url,
    eligible_careers_url,
    jobs_from_bamboohr,
    looks_like_bamboohr,
    marks_bamboohr_body,
    tenant_from_url,
)
from crawler.plugins.un_careers_feed import is_un_careers_feed, un_feed_jobs
from crawler_v2 import cornerstone as cornerstone_fields
from crawler_v2 import job_pages
from crawler_v2.ats_feeds import (
    ashby_board,
    ashby_board_url,
    breezy_json_url,
    breezy_tenant,
    extract_ashby_app_data,
    greenhouse_job_url,
    greenhouse_list_url,
    greenhouse_token,
    jazzhr_board_url,
    jazzhr_tenant,
    jobs_from_ashby,
    jobs_from_breezy,
    jobs_from_greenhouse,
    jobs_from_jazzhr,
    jobs_from_lever,
    jobs_from_personio,
    jobs_from_taleo,
    jobs_from_teamtailor,
    jobs_from_workable,
    lever_feed_url,
    lever_site,
    looks_like_ashby,
    looks_like_greenhouse,
    looks_like_lever,
    looks_like_personio,
    looks_like_teamtailor,
    looks_like_workable,
    merge_greenhouse_detail,
    personio_account,
    personio_feed_url,
    taleo_listing_url,
    teamtailor_request_url,
    workable_account,
    workable_feed_url,
)
from crawler_v2.cornerstone import (
    cornerstone_apply_detail,
    cornerstone_context,
    cornerstone_description_missing,
    cornerstone_detail_payload,
    cornerstone_detail_url,
    cornerstone_headers,
    cornerstone_job_ad,
    cornerstone_job_ad_url,
    cornerstone_job_from_row,
    cornerstone_listing_parts,
    cornerstone_listing_url,
    cornerstone_marks,
    cornerstone_search_body,
    cornerstone_search_payload,
    cornerstone_search_url,
)
from crawler_v2.feed_fields import (
    job_from_json_item,
    job_from_rss_entry,
    jobs_array,
    json_listing_report,
)
from crawler_v2.listing_completeness import (
    closed_catalogue_report,
    complete_catalogue,
    general_html_report,
    incomplete,
    rss_incomplete_report,
)
from crawler_v2.oracle import (
    DETAIL_CAP,
    PAGE_CAP,
    PAGE_SIZE,
    oracle_api_base_ok,
    oracle_apply_detail,
    oracle_detail_item,
    oracle_detail_url,
    oracle_job_from_listing,
    oracle_listing_parts,
    oracle_listing_url,
    oracle_offset,
    oracle_requisition_url,
    oracle_rows,
    oracle_site_number,
    oracle_total,
    oracle_wrapper,
)
from crawler_v2.workday import (
    WORKDAY_PAGE_CAP,
    WORKDAY_PAGE_LIMIT,
    jobs_from_workday_page,
    looks_like_workday,
    workday_page_report,
    workday_request,
)

logger = logging.getLogger(__name__)

# Cap on Greenhouse single-job GETs for first_published when the list omits it (W-38 plan).
GREENHOUSE_DETAIL_CAP = 10


def _rss_feed_jobs(body: str, careers_url: str) -> List[Dict]:
    feed = parse_feed_body(body)
    base = careers_url or ""
    jobs = []
    for entry in getattr(feed, "entries", None) or []:
        job = job_from_rss_entry(entry, base)
        if job:
            jobs.append(job)
    return jobs


def _json_api_jobs(body: str, careers_url: str):
    data = json.loads(body)
    base = careers_url or ""
    jobs = []
    for item in jobs_array(data):
        job = job_from_json_item(item, base)
        if job:
            jobs.append(job)
    return jobs, json_listing_report(jobs, data)


def _workable_feed_jobs(body: str, careers_url: str):
    data = json.loads(body)
    if not looks_like_workable(data):
        return None, None
    account = workable_account(careers_url) or "unknown"
    jobs = jobs_from_workable(data, account)
    raw_items = [
        item
        for item in (data.get("jobs") or [])
        if isinstance(item, dict)
        and str(item.get("shortcode") or "").strip()
        and str(item.get("title") or "").strip()
    ]
    report = closed_catalogue_report(
        jobs, data=data, raw_item_count=len(raw_items), allow_dedupe=True
    )
    return jobs, report


def _bamboohr_feed_jobs(body: str, careers_url: str):
    data = json.loads(body)
    if not looks_like_bamboohr(data):
        return None, None
    tenant = tenant_from_url(careers_url) or "unknown"
    return jobs_from_bamboohr(data, tenant)


def _greenhouse_list_jobs(body: str, token: str):
    data = json.loads(body)
    if not looks_like_greenhouse(data):
        return None, None
    return jobs_from_greenhouse(data, token)


def _greenhouse_merge_detail(job: Dict, body: str) -> None:
    try:
        detail = json.loads(body)
    except (TypeError, ValueError):
        return
    if not isinstance(detail, dict):
        return
    merge_greenhouse_detail(job, detail)


def _teamtailor_feed_jobs(body: str) -> List[Dict]:
    # looks_like parses XML; keep it in the worker with jobs_from_* (A2 review).
    if not looks_like_teamtailor(body):
        return []
    return jobs_from_teamtailor(body)


def _lever_feed_jobs(body: str):
    from crawler_v2.listing_completeness import incomplete

    data = json.loads(body)
    if not isinstance(data, list):
        return [], incomplete("not a lever postings list")
    if data and not looks_like_lever(data):
        return [], incomplete("not a lever postings list")
    jobs = jobs_from_lever(data)
    raw_items = [item for item in data if isinstance(item, dict)]
    return jobs, closed_catalogue_report(jobs, raw_item_count=len(raw_items))


def _personio_feed_jobs(body: str, account: str, tld: str):
    from xml.etree import ElementTree

    from crawler_v2.listing_completeness import incomplete

    if not looks_like_personio(body):
        return [], incomplete("not a personio feed")
    jobs = jobs_from_personio(body, account, tld)
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return jobs, closed_catalogue_report(jobs, truncated=True)

    def _tag(name: str) -> str:
        return name.rsplit("}", 1)[-1] if "}" in name else name

    raw = sum(1 for el in root.iter() if _tag(el.tag).lower() == "position")
    return jobs, closed_catalogue_report(jobs, raw_item_count=raw)


def _ashby_board_jobs(body: str, board: str):
    from crawler_v2.listing_completeness import incomplete

    data = extract_ashby_app_data(body)
    if data is None or not looks_like_ashby(data):
        return [], incomplete("not an ashby board embed")
    postings = (data.get("jobBoard") or {}).get("jobPostings") or []
    if not isinstance(postings, list):
        return [], incomplete("not an ashby board embed")
    jobs = jobs_from_ashby(postings, board)
    raw_items = [item for item in postings if isinstance(item, dict)]
    return jobs, closed_catalogue_report(jobs, raw_item_count=len(raw_items))


def _jazzhr_board_jobs(body: str, tenant: str):
    from crawler_v2.listing_completeness import incomplete

    jobs, raw_count, has_paging = jobs_from_jazzhr(body, tenant)
    if has_paging:
        return jobs, incomplete(
            "paging not followed", expected=len(jobs) if jobs else None
        )
    return jobs, closed_catalogue_report(jobs, raw_item_count=raw_count)


# The reader and the general reader's strategy for the current crawl, recorded on its extraction
# log. Task-local: one crawler instance serves concurrent crawls.
LISTING_READER: contextvars.ContextVar = contextvars.ContextVar("listing_reader", default="unknown")
LISTING_STRATEGY: contextvars.ContextVar = contextvars.ContextVar("listing_strategy", default=None)


def _page_fetch(fetch: Fetch):
    """A reader's fetch in the shape the paging walks call: url -> (status, html, stop)."""

    async def page(url: str):
        answer = await fetch(Request(url))
        return answer.status, answer.body, answer.stop

    return page


class _WalkReader(Reader):
    """A reader whose paging walk is a crawler method returning (jobs, report)."""

    walk = ""
    label = ""

    def __init__(self, crawler):
        self._crawler = crawler

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        walk = getattr(self._crawler, self.walk)
        careers_url = source["careers_url"]
        if fetch is None:
            jobs, report = await walk(first.body, careers_url)
        else:
            jobs, report = await walk(first.body, careers_url, fetch=_page_fetch(fetch))
        if not jobs and report is None:
            return None  # not this reader's page
        return ListingResult.from_report(self.name, jobs, report)


class PageUpReader(_WalkReader):
    name = "pageup"
    walk = "_pageup_listing_jobs"
    label = "PageUp career-site reader"

    def marks(self, page: str) -> bool:
        # Weaker than reading cards with exactly one a.job-link: any list-view card, or
        # PageUp's career-site files / "Powered by PageUp" (canary, W-35).
        if not page:
            return False
        lower = page.lower()
        return (
            "list-view--item" in lower
            or "careers-static.pageuppeople.com" in lower
            or "powered by pageup" in lower
        )


class SitesReader(_WalkReader):
    name = "sites-engine"
    walk = "_sites_listing_jobs"
    label = "Sites career-site reader"

    def marks(self, page: str) -> bool:
        # Weaker than acceptance (pager + cards): the Sites pager attribute alone.
        if not page:
            return False
        return (
            'engine="Sites::Engine"' in page
            or "engine='Sites::Engine'" in page
        )


def general_vacancy_count(jobs) -> int:
    """Distinct vacancy links among the rows admission reads as vacancies (admitted, or thin and
    so opened on their job page), by the normalised link the observation path uses. Navigation
    and category links are not vacancies (ICRC, 28 November 2026). A link on the page twice counts
    once, so it cannot make the count match the stated total while a real vacancy goes unread."""
    rows = list(jobs)
    links = set()
    for index in page_verdicts(rows, "html"):
        link = observation_link(rows[index].get("apply_url"))
        if link:
            links.add(link)
    return len(links)


class SuccessFactorsReader(_WalkReader):
    """SuccessFactors Career Site Builder listings (growth plan, step 6). Chosen by the job tiles
    (`li.job-tile` with a title link) or table rows (`table.searchResults tr.data-row`) the page
    shows, never by its address."""

    name = "successfactors"
    walk = "_successfactors_listing_jobs"
    label = "SuccessFactors career-site reader"

    def marks(self, page: str) -> bool:
        # Weaker than acceptance (tiles or table rows with title links): system assets / markers.
        if not page:
            return False
        lower = page.lower()
        return any(
            marker in lower
            for marker in (
                "rmkcdn.successfactors.com",
                "corecsb",
                "j2w.searchresults",
                "job-tile-result-container",
                'id="job-tile-list"',
                "id='job-tile-list'",
                "tile-search-results",
                # Table catalogues: class token searchResults (CSB), not bare data-row.
                'class="searchresults ',
                "class='searchresults ",
                'class="searchresults"',
                "class='searchresults'",
            )
        )


class IcimsReader(_WalkReader):
    """iCIMS plain-page jobs table (growth step 6, known hosts only). The host gate only
    allows this reader to look; the page is claimed only when the parsed table has job links."""

    name = "icims"
    walk = "_icims_listing_jobs"
    label = "iCIMS plain-page reader"

    def marks(self, page: str) -> bool:
        # Weaker than acceptance (eligible host + parsed job cards): table class or CDN/portal.
        if not page:
            return False
        lower = page.lower()
        return any(
            marker in lower
            for marker in (
                "icims_jobstable",
                "icims_jobcarditem",
                "cdn02.icims.com",
                "cdn01.icims.com",
            )
        )


class JobviteReader(_WalkReader):
    """Jobvite public board listing (growth step 6, prosperglobal allowlist first). The host and
    account gate only allow this reader to look; the page is claimed only when same-account job
    links with titles are parsed."""

    name = "jobvite"
    walk = "_jobvite_listing_jobs"
    label = "Jobvite board reader"
    budget_group = "jobvite"

    def marks(self, page: str) -> bool:
        # Weaker than acceptance (allowlisted account + parsed job links): board chrome only.
        if not page:
            return False
        lower = page.lower()
        return any(
            marker in lower
            for marker in (
                "jv-job-list",
                "jv-job-list-name",
                "jobs.jobvite.com",
            )
        )


class GeneralReader(Reader):
    """The rule-based reader: structured data, then the strategy selector's choice.

    Always reports completeness on a finished extract (W-39): complete only with a matching
    stated total (or on-page rows that match it); a teaser with no total stays incomplete.
    """

    name = "general"

    def __init__(self, crawler):
        self._crawler = crawler

    def marks(self, page: str) -> bool:
        # No weaker system mark: the general reader is the fall-through, not a recruitment
        # system. Its "none admitted" and half-drop checks still run (canary, W-35).
        del page
        return False

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        # Clear before the worker runs so a second listing in the same task does not
        # keep the previous strategy if extract leaves it unset.
        LISTING_STRATEGY.set(None)
        jobs, strategy = await asyncio.to_thread(
            self._crawler._extract_jobs_sync, first.body, source["careers_url"]
        )
        LISTING_STRATEGY.set(strategy)
        report = general_html_report(
            first.body,
            jobs,
            vacancies=general_vacancy_count(jobs),
            page_cap=job_pages.NEW_PAGE_CAP,
        )
        return ListingResult.from_report(self.name, jobs, report, strategy=strategy)


def html_readers(crawler) -> List[Reader]:
    return [
        PageUpReader(crawler),
        SitesReader(crawler),
        SuccessFactorsReader(crawler),
        IcimsReader(crawler),
        JobviteReader(crawler),
        GeneralReader(crawler),
    ]


class RssFeedReader(Reader):
    """One RSS or Atom feed body as a listing.

    Always reports incomplete on a finished parse (W-39): a truncated feed looks the same as a
    full one, so it must not count as absence evidence.
    """

    name = "rss-feed"
    source_types = frozenset({"rss"})
    record_class = "rss"
    label = "RSS feed reader"

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        base = source.get("careers_url") or ""
        jobs = await asyncio.to_thread(_rss_feed_jobs, first.body, base)
        logger.info("RSS feed reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, rss_incomplete_report(jobs))


class JsonApiReader(Reader):
    """A generic JSON listing. Reports completeness only when the body states a total.

    Raises ValueError when the body is not JSON, so the crawl fails instead of treating
    HTML or plain text as an empty listing.
    """

    name = "json-api"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    label = "JSON API reader"

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(
                _json_api_jobs, first.body, source.get("careers_url") or ""
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("API body is not JSON") from exc
        logger.info("JSON API reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class WorkableFeedReader(Reader):
    """Workable public widget feed (GET, no key). Recognised from apply.workable.com/{account}."""

    name = "workable-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "workable"
    label = "Workable feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        account = workable_account(source.get("careers_url") or "")
        if not account:
            return None
        return Request(workable_feed_url(account), accept="application/json")

    def marks(self, page: str) -> bool:
        # Weaker than acceptance: widget-shaped JSON or a Workable board host in the body.
        if not page:
            return False
        lower = page.lower()
        return (
            '"shortcode"' in lower
            or "apply.workable.com" in lower
            or ("\"jobs\"" in lower and "\"name\"" in lower and "workable" in lower)
        )

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(
                _workable_feed_jobs, first.body, source.get("careers_url") or ""
            )
        except (TypeError, ValueError):
            return None
        if jobs is None:
            return None
        logger.info("Workable feed reader found %s jobs", len(jobs))
        # Widget has no catalogue total; multi-location rows are merged by shortcode (W-39).
        return ListingResult.from_report(self.name, jobs, report)


class GreenhouseFeedReader(Reader):
    """Greenhouse Job Board API (GET, no key). Recognised from job-boards.greenhouse.io/{token}."""

    name = "greenhouse-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "greenhouse"
    label = "Greenhouse feed reader"
    # The crawl hands it the source's saved jobs as source["saved_jobs"] (C-4).
    reads_saved_jobs = True

    def first_request(self, source: Dict) -> Optional[Request]:
        token = greenhouse_token(source.get("careers_url") or "")
        if not token:
            return None
        return Request(greenhouse_list_url(token), accept="application/json")

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return (
            '"absolute_url"' in lower
            or "boards-api.greenhouse.io" in lower
            or "job-boards.greenhouse.io" in lower
            or ('"meta"' in lower and '"total"' in lower and '"jobs"' in lower)
        )

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        token = greenhouse_token(source.get("careers_url") or "") or "unknown"
        try:
            jobs, report = await asyncio.to_thread(_greenhouse_list_jobs, first.body, token)
        except (TypeError, ValueError):
            return None
        if jobs is None:
            return None
        if fetch is not None and token != "unknown":
            await _fill_greenhouse_posted_on(jobs, token, fetch, source.get("saved_jobs"))
        logger.info("Greenhouse feed reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


def _detail_refusal(answer: Response) -> bool:
    """True when further Greenhouse detail GETs must stop (refusals / challenges / budgets).

    A successful empty stop at HTTP 200 is not a refusal. Any other 2xx with a stop (including
    challenge pages named without the word "challenge", e.g. Akamai), and 401/403/429, stop the
    remainder of the detail cap.
    """
    if answer.status in (401, 403, 429):
        return True
    # Non-200 2xx answers are refusals under the fetch policy (e.g. HTTP 202).
    if 200 < answer.status < 300:
        return True
    stop = (answer.stop or "").strip()
    if answer.status == 200 and stop:
        return True
    if not stop:
        return False
    lower = stop.lower()
    return any(
        marker in lower
        for marker in (
            "challenge",
            "refused",
            "akamai",
            "shared host budget",
            "request budget",
            "time budget",
            "stopped after a refusal",
            "robots.txt",
            "host busy",
        )
    )


async def _fill_greenhouse_posted_on(
    jobs: List[Dict], token: str, fetch: Fetch, saved: Optional[Dict] = None
) -> None:
    """Fetch single-job bodies for first_published, capped; stop further fetches on refusal.

    A 404 or malformed body skips that job only; a refusal stops the remainder of the cap.
    A job saved with a posting date is not fetched (C-4): the save keeps the stored day.
    """
    missing = []
    for job in jobs:
        if job.get("posted_on") or not job.get("reference"):
            continue
        known = job_pages.saved_listing_match(saved, job.get("apply_url"))
        if known is not None and known.has_posted_on:
            continue
        missing.append(job)
    for job in missing[:GREENHOUSE_DETAIL_CAP]:
        answer = await fetch(Request(greenhouse_job_url(token, job["reference"])))
        if _detail_refusal(answer):
            logger.info(
                "Greenhouse single-job fetch refused (%s); no further detail requests",
                answer.stop or answer.status,
            )
            return
        if answer.stop or answer.status != 200 or not (answer.body or "").strip():
            # Missing job or empty answer: skip this id, keep trying within the cap.
            continue
        await asyncio.to_thread(_greenhouse_merge_detail, job, answer.body)


class TeamtailorFeedReader(Reader):
    """Teamtailor public jobs.rss (GET, no key). Recognised from *.teamtailor.com boards."""

    name = "teamtailor-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "teamtailor"
    label = "Teamtailor feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        feed = teamtailor_request_url(source.get("careers_url") or "")
        if not feed:
            return None
        return Request(feed, accept="application/rss+xml")

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return (
            "teamtailor.com" in lower
            or "<rss" in lower and "jobs.rss" in lower
            or "remotestatus" in lower
        )

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        recognised = self.first_request(source) is not None
        if not recognised:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        jobs = await asyncio.to_thread(_teamtailor_feed_jobs, first.body)
        logger.info("Teamtailor feed reader found %s jobs", len(jobs))
        # Teamtailor jobs.rss is generic RSS: truncation is invisible (W-39).
        return ListingResult.from_report(self.name, jobs, rss_incomplete_report(jobs))


class LeverFeedReader(Reader):
    """Lever public Postings API (GET, no key). Recognised from jobs.lever.co/{site}."""

    name = "lever-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "lever"
    label = "Lever feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        parsed = lever_site(source.get("careers_url") or "")
        if not parsed:
            return None
        site, api_host = parsed
        return Request(lever_feed_url(site, api_host), accept="application/json")

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return (
            "hostedurl" in lower
            or "api.lever.co" in lower
            or "jobs.lever.co" in lower
        )

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        recognised = self.first_request(source) is not None
        if not recognised:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(_lever_feed_jobs, first.body)
        except (TypeError, ValueError):
            return ListingResult(self.name)
        logger.info("Lever feed reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class PersonioFeedReader(Reader):
    """Personio public XML feed (GET, no key). Recognised from *.jobs.personio.{com|de}."""

    name = "personio-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "personio"
    label = "Personio feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        parsed = personio_account(source.get("careers_url") or "")
        if not parsed:
            return None
        account, tld = parsed
        return Request(personio_feed_url(account, tld), accept="application/xml")

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return "workzag-jobs" in lower or "jobs.personio." in lower

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        recognised = self.first_request(source) is not None
        if not recognised:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        parsed = personio_account(source.get("careers_url") or "")
        if not parsed:
            return ListingResult(self.name)
        account, tld = parsed
        jobs, report = await asyncio.to_thread(
            _personio_feed_jobs, first.body, account, tld
        )
        logger.info("Personio feed reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class AshbyFeedReader(Reader):
    """Ashby public board HTML (__appData jobPostings). Recognised from jobs.ashbyhq.com/{board}.

    Live first_request stays on the board host. Do not fetch api.ashbyhq.com while its
    robots.txt returns 401/403/429 (AidJobs refuse policy, 7 November 2026).
    """

    name = "ashby-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "ashby"
    label = "Ashby board reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        board = ashby_board(source.get("careers_url") or "")
        if not board:
            return None
        # Board HTML GET (not api.ashbyhq.com). Accept left default for HTML.
        return Request(ashby_board_url(board))

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return (
            "window.__appdata" in lower
            or "jobs.ashbyhq.com" in lower
            or "jobpostings" in lower
        )

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        board = ashby_board(source.get("careers_url") or "")
        if not board:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(_ashby_board_jobs, first.body, board)
        except (TypeError, ValueError):
            return ListingResult(self.name)
        logger.info("Ashby board reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class JazzHRFeedReader(Reader):
    """JazzHR public /apply HTML listing. Recognised from {tenant}.applytojob.com/apply.

    Live first_request is the board HTML GET. Survey apply.xml / portal XML paths are not
    used (cool-down: 404 or marketing redirect; jazzhr-reader-plan.md).
    """

    name = "jazzhr-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "jazzhr"
    label = "JazzHR board reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        tenant = jazzhr_tenant(source.get("careers_url") or "")
        if not tenant:
            return None
        return Request(jazzhr_board_url(tenant))

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return "applytojob.com" in lower or (
            "list-group-item-heading" in lower and "/apply/" in lower
        )

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        tenant = jazzhr_tenant(source.get("careers_url") or "")
        if not tenant:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(_jazzhr_board_jobs, first.body, tenant)
        except (TypeError, ValueError):
            return ListingResult(self.name)
        logger.info("JazzHR board reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


def _breezy_feed_jobs(body: str, tenant: str):
    from crawler_v2.listing_completeness import incomplete

    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return [], incomplete("not a breezy catalogue")
    if not isinstance(data, list):
        return [], incomplete("not a breezy catalogue")
    jobs = jobs_from_breezy(data, tenant)
    return jobs, closed_catalogue_report(jobs, raw_item_count=len(data))


class BreezyFeedReader(Reader):
    """Breezy public `/json` catalogue. Recognised from `{tenant}.breezy.hr`.

    Live first_request is the tenant JSON GET. HTML listing pages are evidence only
    (breezy-reader-plan.md).
    """

    name = "breezy-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "breezy"
    label = "Breezy feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        tenant = breezy_tenant(source.get("careers_url") or "")
        if not tenant:
            return None
        return Request(breezy_json_url(tenant), accept="application/json")

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return "breezy.hr" in lower or "breezy-portal" in lower

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        tenant = breezy_tenant(source.get("careers_url") or "")
        if not tenant:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(_breezy_feed_jobs, first.body, tenant)
        except (TypeError, ValueError):
            return ListingResult(self.name)
        logger.info("Breezy feed reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


def _taleo_listing_jobs(body: str, listing_url: str):
    return jobs_from_taleo(body, listing_url)


class TaleoListingReader(Reader):
    """Taleo Business Edition searchResults listing. Recognised from *.tbe.taleo.net.

    Live first_request is the searchResults GET with org and cws. A jobSearch address
    with those parameters is rewritten to searchResults (taleo-reader-plan.md).
    """

    name = "taleo-listing"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "taleo"
    label = "Taleo listing reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        listing = taleo_listing_url(source.get("careers_url") or "")
        if not listing:
            return None
        return Request(listing)

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return "oracletaleocwsv2" in lower or "tbe.taleo.net" in lower

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        listing = taleo_listing_url(source.get("careers_url") or "")
        if not listing:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(_taleo_listing_jobs, first.body, listing)
        except (TypeError, ValueError):
            return ListingResult(self.name)
        logger.info("Taleo listing reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


def _oracle_report(
    jobs: List[Dict],
    *,
    complete: bool,
    expected: Optional[int],
    pages: int,
    stop: Optional[str],
):
    if complete and expected is not None:
        return complete_catalogue(expected, pages=pages, stop=stop)
    return incomplete(stop or "pager short", expected=expected, pages=pages)


class OracleListingReader(Reader):
    """Oracle Candidate Experience listing. Recognised from *.fa.*.oraclecloud.com.

    Live first_request is the rewritten listing HTML GET. The site number comes from
    data-sitenumber, then requisition pages of 25 and detail GETs follow
    (oracle-reader-plan.md).
    """

    name = "oracle-listing"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "oracle"
    label = "Oracle listing reader"
    reads_saved_jobs = True

    def first_request(self, source: Dict) -> Optional[Request]:
        listing = oracle_listing_url(source.get("careers_url") or "")
        if not listing:
            return None
        return Request(listing)

    def marks(self, page: str) -> bool:
        if not page:
            return False
        lower = page.lower()
        return "data-sitenumber" in lower and "candidateexperience" in lower

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        listing = oracle_listing_url(source.get("careers_url") or "")
        if not listing:
            return None
        parts = oracle_listing_parts(listing)
        if parts is None:
            return ListingResult.from_report(
                self.name, [], incomplete("unreadable listing")
            )
        host, lang, site_path = parts
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult.from_report(
                self.name, [], incomplete(first.stop or "unreadable listing")
            )
        site_number = oracle_site_number(first.body)
        if not site_number or not oracle_api_base_ok(first.body, host):
            return ListingResult.from_report(
                self.name, [], incomplete("unreadable listing")
            )
        if fetch is None:
            return ListingResult.from_report(
                self.name, [], incomplete("stated total unread")
            )

        jobs: List[Dict] = []
        seen: set[str] = set()
        pages = 0
        expected: Optional[int] = None
        stop: Optional[str] = None
        offset = 0
        listing_done = False

        while pages < PAGE_CAP:
            answer = await fetch(
                Request(
                    oracle_requisition_url(host, site_number, offset),
                    accept="application/json",
                )
            )
            pages += 1
            if answer.stop == "first page only":
                stop = "stated total unread"
                break
            if answer.status in (401, 403, 429) or answer.stop:
                stop = answer.stop or "pager short"
                break
            if answer.status != 200 or not (answer.body or "").strip():
                stop = answer.stop or "pager short"
                break
            wrapper, reason = oracle_wrapper(answer.body)
            if reason or wrapper is None:
                stop = reason or "unreadable JSON"
                break
            rows = oracle_rows(wrapper)
            if rows is None:
                stop = "unreadable JSON"
                break
            page_offset = oracle_offset(wrapper)
            if page_offset != offset:
                stop = "pager short"
                break
            page_total = oracle_total(wrapper)
            if expected is None:
                if page_total is None:
                    for row in rows:
                        job = oracle_job_from_listing(row, host, lang, site_path)
                        if job and job["reference"] not in seen:
                            seen.add(job["reference"])
                            jobs.append(job)
                    stop = "stated total unread"
                    break
                expected = page_total
            elif (
                page_total is not None
                and page_total > 0
                and page_total != expected
            ):
                stop = "pager short"
                break
            added = 0
            for row in rows:
                job = oracle_job_from_listing(row, host, lang, site_path)
                if job is None:
                    continue
                if job["reference"] in seen:
                    continue
                seen.add(job["reference"])
                jobs.append(job)
                added += 1
            if rows and added == 0:
                stop = "pager short"
                break
            if expected == 0 and not jobs and not rows:
                listing_done = True
                break
            if expected is not None and len(seen) == expected:
                listing_done = True
                break
            if expected is not None and len(seen) > expected:
                stop = "pager short"
                break
            if len(rows) < PAGE_SIZE:
                stop = "pager short"
                break
            if not rows:
                stop = "pager short"
                break
            offset += PAGE_SIZE
        else:
            if expected is not None and len(seen) < expected:
                stop = "page cap"

        if expected == 0 and not jobs and stop is None:
            report = complete_catalogue(0, pages=pages, stop="empty catalogue")
            logger.info("Oracle listing reader found 0 jobs")
            return ListingResult.from_report(self.name, jobs, report)

        if not listing_done and stop is None:
            stop = "pager short"

        details_ok = True
        detail_stop: Optional[str] = None
        saved = source.get("saved_jobs")
        detailed: set[int] = set()
        if listing_done and stop is None:
            # A saved job's detail is not downloaded again (C-4) except in turn; it still counts
            # as read. Only the required rows count toward the cap, and a rotation read that
            # fails other than by refusal leaves the listing complete.
            required, rotation = job_pages.api_detail_reads(jobs, source, deadline_on_detail=True)
            to_read = required + rotation[: max(0, DETAIL_CAP - len(required))]
            limit = min(len(to_read), DETAIL_CAP)
            if len(required) > DETAIL_CAP:
                details_ok = False
                detail_stop = "detail cap"
            rotating = {id(job) for job in rotation}
            for job in to_read[:limit]:
                answer = await fetch(
                    Request(
                        oracle_detail_url(host, site_number, job["reference"]),
                        accept="application/json",
                    )
                )
                if _detail_refusal(answer):
                    details_ok = False
                    detail_stop = "job detail unread"
                    break
                if answer.stop or answer.status != 200 or not (answer.body or "").strip():
                    if job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    details_ok = False
                    detail_stop = "job detail unread"
                    continue
                detail = oracle_detail_item(answer.body, job["reference"])
                if detail is None:
                    if job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    details_ok = False
                    detail_stop = "job detail unread"
                    continue
                oracle_apply_detail(job, detail)
                detailed.add(id(job))
                if not str(job.get("title") or "").strip():
                    if job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    details_ok = False
                    detail_stop = "job detail unread"
            if not details_ok and detail_stop is None:
                detail_stop = "job detail unread"
        elif fetch is not None and jobs and stop in (None, "stated total unread", "pager short"):
            pass

        if listing_done and stop is None and details_ok and detail_stop is None:
            if fetch is not None and jobs:
                # A probe refuses details with "first page only", which leaves them unread.
                pass
            report = _oracle_report(
                jobs, complete=True, expected=expected, pages=pages, stop=None
            )
        else:
            final_stop = stop
            if listing_done and stop is None:
                final_stop = detail_stop or "job detail unread"
            elif stop is None:
                final_stop = "pager short"
            if (
                not listing_done
                and expected is not None
                and len(seen) == expected
                and stop is None
            ):
                final_stop = "job detail unread"
            report = _oracle_report(
                jobs,
                complete=False,
                expected=expected,
                pages=pages,
                stop=final_stop,
            )
            if jobs and fetch is not None and not listing_done and expected is not None:
                if len(seen) < expected and final_stop == "job detail unread":
                    report = _oracle_report(
                        jobs,
                        complete=False,
                        expected=expected,
                        pages=pages,
                        stop="stated total unread",
                    )

        # fetch=None is handled above. When details were refused, keep listing rows.
        if listing_done and stop is None and not details_ok:
            report = _oracle_report(
                jobs,
                complete=False,
                expected=expected,
                pages=pages,
                stop=detail_stop or "job detail unread",
            )

        for job in jobs:
            known = job_pages.saved_listing_match(saved, job["apply_url"])
            if known is not None and id(job) not in detailed:
                job_pages.keep_saved_row(job, known)
                if known.has_posted_on:
                    # The stored day is the detail's ExternalPostedStartDate.
                    job.pop("posted_on", None)

        logger.info("Oracle listing reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class CornerstoneListingReader(Reader):
    """Cornerstone career-site listing. Recognised from {tenant}.csod.com.

    first_request is the rewritten listing HTML GET. The search POST and detail
    GETs follow (cornerstone-reader-plan.md).
    """

    name = "cornerstone-listing"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "cornerstone"
    label = "Cornerstone listing reader"
    reads_saved_jobs = True

    def first_request(self, source: Dict) -> Optional[Request]:
        listing = cornerstone_listing_url(source.get("careers_url") or "")
        if not listing:
            return None
        return Request(listing)

    def marks(self, page: str) -> bool:
        return cornerstone_marks(page)

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        listing = cornerstone_listing_url(source.get("careers_url") or "")
        if not listing:
            return None
        parts = cornerstone_listing_parts(listing)
        if parts is None:
            return ListingResult.from_report(
                self.name, [], incomplete("unreadable listing")
            )
        host, url_cid = parts
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult.from_report(
                self.name, [], incomplete(first.stop or "unreadable listing")
            )
        if not self.marks(first.body):
            return ListingResult.from_report(
                self.name, [], incomplete("unreadable listing")
            )
        context = cornerstone_context(first.body)
        if context is None or str(context["cid"]) != url_cid:
            return ListingResult.from_report(
                self.name, [], incomplete("unreadable listing")
            )
        if fetch is None:
            return ListingResult.from_report(
                self.name, [], incomplete("stated total unread")
            )

        jobs: List[Dict] = []
        seen: set[str] = set()
        pages = 0
        expected: Optional[int] = None
        stop: Optional[str] = None
        listing_done = False
        page_number = 1
        headers = cornerstone_headers(context)

        while pages < cornerstone_fields.PAGE_CAP:
            answer = await fetch(
                Request(
                    cornerstone_search_url(context["cloud"]),
                    method="POST",
                    json_body=cornerstone_search_body(context, page_number),
                    accept="application/json",
                    headers=headers,
                )
            )
            pages += 1
            if answer.stop == "first page only":
                stop = (
                    "job detail unread"
                    if expected is not None and len(seen) == expected
                    else "stated total unread"
                )
                break
            if answer.status in (401, 403, 429) or answer.stop:
                stop = answer.stop or "pager short"
                break
            if answer.status != 200 or not (answer.body or "").strip():
                stop = "pager short"
                break
            rows, total, reason = cornerstone_search_payload(answer.body)
            if reason or rows is None:
                stop = reason or "unreadable JSON"
                break
            later_total_missing = False
            if pages == 1:
                expected = total if type(total) is int and total >= 0 else None
            elif total is None:
                later_total_missing = True
            elif expected is not None and total != expected:
                stop = "pager short"
            added = 0
            for row in rows:
                job = cornerstone_job_from_row(row, host, context)
                if job is None or job["reference"] in seen:
                    continue
                seen.add(job["reference"])
                jobs.append(job)
                added += 1
            if expected is None:
                stop = stop or "stated total unread"
                break
            if later_total_missing:
                stop = "stated total unread"
                break
            if stop:
                break
            if expected == 0 and not jobs and not rows:
                listing_done = True
                break
            if rows and added == 0:
                stop = "pager short"
                break
            if len(seen) > expected:
                stop = "pager short"
                break
            if len(seen) == expected:
                listing_done = True
                break
            if not rows and len(seen) < expected:
                stop = "pager short"
                break
            if len(rows) < cornerstone_fields.PAGE_SIZE:
                if len(seen) != expected:
                    stop = "pager short"
                else:
                    listing_done = True
                break
            if stop:
                break
            page_number += 1
        else:
            if expected is not None and len(seen) < expected and stop is None:
                stop = "page cap"

        if expected == 0 and not jobs and stop is None:
            report = complete_catalogue(0, pages=pages, stop="empty catalogue")
            logger.info("Cornerstone listing reader found 0 jobs")
            return ListingResult.from_report(self.name, jobs, report)

        details_ok = True
        detail_stop: Optional[str] = None
        detail_requests = 0
        saved = source.get("saved_jobs")
        detailed: set[int] = set()
        if jobs and ((listing_done and stop is None) or stop == "page cap"):
            # A saved job's detail is not downloaded again (C-4) except in turn; it still counts
            # as read. The listing carries the deadline: a different one is read again. The cap
            # reached, or a read that fails other than by refusal, on a rotation row leaves the
            # listing complete (every required row is read).
            required, rotation = job_pages.api_detail_reads(jobs, source)
            rotating = {id(job) for job in rotation}
            for job in required + rotation:
                if detail_requests >= cornerstone_fields.DETAIL_CAP:
                    if id(job) not in rotating:
                        details_ok = False
                        detail_stop = "detail cap"
                    break
                answer = await fetch(
                    Request(
                        cornerstone_detail_url(
                            host, job["reference"], context["cultureID"]
                        ),
                        accept="application/json",
                        headers=headers,
                    )
                )
                detail_requests += 1
                if answer.stop == "first page only":
                    details_ok = False
                    detail_stop = (
                        "job detail unread"
                        if expected is not None and len(seen) == expected
                        else "stated total unread"
                    )
                    break
                if _detail_refusal(answer) or (answer.stop or "") in POLITENESS_STOPS:
                    details_ok = False
                    detail_stop = "job detail unread"
                    break
                if answer.stop or answer.status != 200 or not (answer.body or "").strip():
                    if job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    details_ok = False
                    detail_stop = "job detail unread"
                    continue
                detail = cornerstone_detail_payload(answer.body)
                if detail is None:
                    if job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    details_ok = False
                    detail_stop = "job detail unread"
                    continue
                description = cornerstone_apply_detail(job, detail)
                detailed.add(id(job))
                if description:
                    job["description"] = description
                elif cornerstone_description_missing(detail.get("externalDescription")):
                    if detail_requests >= cornerstone_fields.DETAIL_CAP:
                        if job_pages.drop_rotation_read(job, rotating, detailed):
                            break
                        details_ok = False
                        detail_stop = "detail cap"
                        break
                    advert = await fetch(
                        Request(
                            cornerstone_job_ad_url(
                                host,
                                context["cid"],
                                job["reference"],
                                context["cultureID"],
                            ),
                            accept="application/json",
                            headers=headers,
                        )
                    )
                    detail_requests += 1
                    if _detail_refusal(advert) or (advert.stop or "") in POLITENESS_STOPS:
                        details_ok = False
                        detail_stop = "job detail unread"
                        break
                    if (
                        advert.stop
                        or advert.status != 200
                        or not (advert.body or "").strip()
                    ):
                        if job_pages.drop_rotation_read(job, rotating, detailed):
                            continue
                        details_ok = False
                        detail_stop = "job detail unread"
                        continue
                    text = cornerstone_job_ad(advert.body)
                    if text:
                        job["description"] = text
                    elif job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    else:
                        details_ok = False
                        detail_stop = "job detail unread"
                if not str(job.get("title") or "").strip():
                    if job_pages.drop_rotation_read(job, rotating, detailed):
                        continue
                    details_ok = False
                    detail_stop = "job detail unread"

        if (
            listing_done
            and stop is None
            and details_ok
            and detail_stop is None
        ):
            report = complete_catalogue(expected or 0, pages=pages, stop=None)
        elif stop == "page cap":
            report = incomplete("page cap", expected=expected, pages=pages)
        else:
            final_stop = stop
            if listing_done and stop is None:
                final_stop = detail_stop or "job detail unread"
            elif stop is None:
                final_stop = "pager short"
            if (
                not listing_done
                and expected is not None
                and len(seen) == expected
                and stop in (None, "job detail unread")
            ):
                final_stop = stop or "job detail unread"
            if (
                not listing_done
                and expected is not None
                and len(seen) < expected
                and (stop in (None, "stated total unread") or final_stop == "job detail unread")
                and stop != "page cap"
                and stop != "pager short"
            ):
                final_stop = stop or "stated total unread"
            report = incomplete(final_stop or "pager short", expected=expected, pages=pages)

        for job in jobs:
            known = job_pages.saved_listing_match(saved, job["apply_url"])
            if known is not None and id(job) not in detailed:
                job_pages.keep_saved_row(job, known)

        logger.info("Cornerstone listing reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class WorkdayReader(Reader):
    """Workday public job search (growth plan step 6). Recognised from *.myworkdayjobs.com."""

    name = "workday"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    budget_group = "workday"
    label = "Workday search reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        return workday_request(source.get("careers_url") or "")

    def marks(self, page: str) -> bool:
        return looks_like_workday(page)

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        base = source.get("careers_url") or ""
        if workday_request(base) is None:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        page_jobs, expected, _raw_count = await asyncio.to_thread(
            jobs_from_workday_page, first.body, base
        )
        if page_jobs is None:
            # Recognised board but body is not Workday search JSON — stay on this reader.
            return ListingResult.from_report(
                self.name,
                [],
                incomplete("unparsed Workday search body", pages=1),
            )
        jobs = list(page_jobs)
        seen = {str(job.get("reference") or job.get("apply_url") or "") for job in jobs}
        pages = 1
        stop: Optional[str] = None
        if expected is None:
            stop = "no stated total"
        elif expected == 0 and not jobs:
            report = workday_page_report(
                jobs=jobs, expected=0, pages=1, stop="empty catalogue", complete=True
            )
            logger.info("Workday search reader found 0 jobs")
            return ListingResult.from_report(self.name, jobs, report)
        elif len(jobs) >= expected:
            report = workday_page_report(
                jobs=jobs, expected=expected, pages=1, stop=None, complete=True
            )
            logger.info("Workday search reader found %s jobs", len(jobs))
            return ListingResult.from_report(self.name, jobs, report)
        elif fetch is None:
            stop = "first page only"
        else:
            offset = WORKDAY_PAGE_LIMIT
            while len(jobs) < expected and pages < WORKDAY_PAGE_CAP:
                request = workday_request(base, offset=offset)
                if request is None:
                    stop = "board address unreadable"
                    break
                answer = await fetch(request)
                pages += 1
                if answer.status in (401, 403, 429) or (
                    answer.stop and answer.status != 200
                ):
                    stop = answer.stop or f"HTTP {answer.status}"
                    break
                if answer.stop or answer.status != 200 or not (answer.body or "").strip():
                    stop = answer.stop or (
                        f"HTTP {answer.status}" if answer.status else "empty page"
                    )
                    break
                more, page_total, _more_raw = await asyncio.to_thread(
                    jobs_from_workday_page, answer.body, base
                )
                if more is None:
                    stop = "unparsed Workday search body"
                    break
                # Workday CXS often returns total: 0 on later pages while still sending
                # jobPostings. Keep page-1 expected; ignore later-page total when jobs arrive.
                # A positive later total that differs, with an empty/no-new page, still stops.
                later_total_mismatch = (
                    page_total is not None
                    and expected is not None
                    and page_total > 0
                    and page_total != expected
                )
                if not more:
                    if later_total_mismatch:
                        stop = f"total changed from {expected} to {page_total}"
                    elif len(jobs) >= expected:
                        stop = None
                    else:
                        stop = f"empty page at offset {offset}"
                    break
                added = 0
                for job in more:
                    key = str(job.get("reference") or job.get("apply_url") or "")
                    if key and key in seen:
                        continue
                    if key:
                        seen.add(key)
                    jobs.append(job)
                    added += 1
                if added == 0:
                    if later_total_mismatch:
                        stop = f"total changed from {expected} to {page_total}"
                    else:
                        stop = f"no new jobs at offset {offset}"
                    break
                offset += WORKDAY_PAGE_LIMIT
            else:
                if pages >= WORKDAY_PAGE_CAP and expected is not None and len(jobs) < expected:
                    stop = f"page cap {WORKDAY_PAGE_CAP}"
                elif expected is not None and len(jobs) < expected:
                    stop = f"read {len(jobs)} of {expected}"
                elif expected is not None and len(jobs) >= expected:
                    stop = None

        complete = (
            expected is not None
            and stop is None
            and len(jobs) >= expected
        )
        if complete:
            report = workday_page_report(
                jobs=jobs, expected=expected, pages=pages, stop=None, complete=True
            )
        else:
            report = workday_page_report(
                jobs=jobs,
                expected=expected if expected is not None else (len(jobs) or None),
                pages=pages,
                stop=stop or "incomplete",
                complete=False,
            )
        logger.info("Workday search reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class BambooHRFeedReader(Reader):
    """BambooHR public careers list (GET /careers/list JSON). Wave A allowlist only."""

    name = "bamboohr-feed"
    source_types = frozenset({"api", "json"})
    record_class = "api"
    # Per-tenant hosts: no shared budget_group in the first reader PR.
    label = "BambooHR feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        careers_url = source.get("careers_url") or ""
        if not eligible_careers_url(careers_url):
            return None
        tenant = tenant_from_url(careers_url)
        if not tenant:
            return None
        return Request(careers_list_url(tenant), accept="application/json")

    def marks(self, page: str) -> bool:
        return marks_bamboohr_body(page)

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        recognised = self.first_request(source) is not None
        if not recognised:
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        try:
            jobs, report = await asyncio.to_thread(
                _bamboohr_feed_jobs, first.body, source.get("careers_url") or ""
            )
        except (TypeError, ValueError):
            # Marketing HTML / non-JSON after a closed-tenant redirect — no claim.
            return None
        if jobs is None:
            return None
        logger.info("BambooHR feed reader found %s jobs", len(jobs))
        return ListingResult.from_report(self.name, jobs, report)


class UnCareersFeedReader(Reader):
    """The UN careers site's job feed (careers.un.org/jobfeed; growth plan step 6, W-41 part 1).

    Recognised by its address only, and only in the RSS path; any other feed falls through to the
    generic RSS reader. Always reports incomplete: the feed states no catalogue total, so a
    missing item never counts as absence (W-39).
    """

    name = "un-careers-feed"
    source_types = frozenset({"rss"})
    record_class = "rss"
    label = "UN careers feed reader"

    def first_request(self, source: Dict) -> Optional[Request]:
        # Declared so that a recognised feed which lists nothing (or an HTML page at its address)
        # stays on this reader's result and does not fall through to the generic RSS reader.
        base = source.get("careers_url") or ""
        if not is_un_careers_feed(base):
            return None
        return Request(base, accept="application/rss+xml")

    def marks(self, page: str) -> bool:
        # Weaker than recognition by address: the site's host with an RSS body or its job links.
        if not page:
            return False
        lower = page.lower()
        return "careers.un.org" in lower and ("<rss" in lower or "jobsearchdescription" in lower)

    async def read(self, first: Response, source: Dict, fetch: Optional[Fetch] = None):
        del fetch
        base = source.get("careers_url") or ""
        if not is_un_careers_feed(base):
            return None
        if first.stop or first.status != 200 or not (first.body or "").strip():
            return ListingResult(self.name)
        jobs = await asyncio.to_thread(un_feed_jobs, first.body, base)
        logger.info("UN careers feed reader found %s jobs", len(jobs))
        report = incomplete(
            "UN careers feed has no catalogue total", expected=len(jobs) or None
        )
        return ListingResult.from_report(self.name, jobs, report)


def rss_readers(_crawler=None) -> List[Reader]:
    # The UN careers feed is recognised by its address before the generic RSS reader (W-41).
    return [UnCareersFeedReader(), RssFeedReader()]


def api_readers(_crawler=None) -> List[Reader]:
    return [
        WorkableFeedReader(),
        GreenhouseFeedReader(),
        TeamtailorFeedReader(),
        LeverFeedReader(),
        PersonioFeedReader(),
        AshbyFeedReader(),
        JazzHRFeedReader(),
        BreezyFeedReader(),
        TaleoListingReader(),
        OracleListingReader(),
        CornerstoneListingReader(),
        WorkdayReader(),
        BambooHRFeedReader(),
        JsonApiReader(),
    ]


def resolve_feed_request(
    readers: List[Reader], source: Dict
) -> Tuple[Optional[Reader], Optional[Request]]:
    """The first reader that recognises this source's address, and its first request."""
    for reader in readers:
        request = reader.first_request(source)
        if request is not None:
            return reader, request
    return None, None


async def read_listing(
    readers: List[Reader], first: Response, source: Dict, fetch: Optional[Fetch] = None
) -> ListingResult:
    """The first reader's result with rows; the last reader's whatever it reads."""
    *tried, last = readers
    for reader in tried:
        label = getattr(reader, "label", reader.name)
        try:
            result = await reader.read(first, source, fetch)
        except Exception as e:
            logger.warning(f"{label} failed: {e}, falling back to rule-based")
            continue
        if result is not None and result.jobs:
            logger.info(f"{label} found {len(result.jobs)} jobs")
            return result
        if result is not None and result.jobs == [] and reader.first_request(source) is not None:
            # Recognised feed that listed zero jobs — do not fall through.
            return result
    result = await last.read(first, source, fetch)
    return result if result is not None else ListingResult(last.name)
