"""T-1 safety net: the branches of SimpleCrawler.crawl_source.

Each test fakes the crawler's own seams (the first-page fetch, the listing reader, the job-page
reader, the saved-jobs read and the run's save) and checks which branch the crawl takes and what
it reports. The own-site case runs the real readers on a synthetic careers page with a pager.
No network, no database. The run's save is a fake, so nothing here pins the save counts or the
save summary line (both change in Q-3).
"""
from __future__ import annotations

import asyncio
import types
from pathlib import Path

import pytest

import core.rollout_config as rollout_config
from contracts.outbound import FetchResult, crawl_budget
from crawler_v2 import simple_crawler
from crawler_v2.job_pages import (
    ROTATION_CRAWLS,
    SITES_WAF_LISTING_PAGE_SKIP,
    link_key,
    rotation_bucket,
    saved_job,
)
from crawler_v2.listing_completeness import complete_catalogue
from crawler_v2.listing_fingerprint import listing_ids_fingerprint
from crawler_v2.simple_crawler import LISTING_READER, LISTING_STRATEGY, SimpleCrawler

FIXTURES = Path(__file__).parent / "fixtures" / "own_site"
CAREERS = "https://relief.example/careers/vacancies"
SOURCE = {"id": "src-t1", "org_name": "Example Relief", "careers_url": CAREERS,
          "source_type": "html"}
LISTING_HTML = "<html><body><ul><li>listing</li></ul></body></html>"
EMPTY_COUNTS = {"found": 0, "inserted": 0, "updated": 0, "skipped": 0}


class _Logger:
    def __init__(self):
        self.extractions = []
        self.failed = []

    def log_extraction(self, **kwargs):
        self.extractions.append(kwargs)

    def log_failed_insert(self, **kwargs):
        self.failed.append(kwargs)


class _Run:
    token = "run-t1"

    def __init__(self):
        self.saved = []

    async def save(self, save_jobs, jobs, source_id, org_name, **kwargs):
        self.saved.append([dict(job) for job in jobs])
        return {"inserted": 0, "updated": 0, "skipped": 0, "failed": 0,
                "observed": len(jobs)}


def _row(n, host="relief.example"):
    return {"title": f"Programme Officer {n}",
            "apply_url": f"https://{host}/careers/vacancies/{2000 + n}-programme-officer",
            "location_raw": "Nairobi, Kenya"}


@pytest.fixture
def crawler(monkeypatch):
    """A SimpleCrawler whose database reads, stored copies and job pages are all fakes."""
    monkeypatch.setattr(
        rollout_config, "_rollout_config",
        types.SimpleNamespace(should_use_new_extractor=lambda url: False, rollout_percent=0),
    )
    crawler = SimpleCrawler("postgresql://unused@127.0.0.1/none")
    crawler.html_storage = None
    crawler.quality_scorer = None
    crawler.extraction_logger = _Logger()
    crawler.fetched = []
    crawler.opened = []
    crawler.saved_reads = []
    crawler.hash_reads = []

    async def fetch_page(url):
        crawler.fetched.append(url)
        return 200, LISTING_HTML, ""

    def saved_jobs_for_pages(source_id, token):
        crawler.saved_reads.append((source_id, token))
        return {}, 0, None

    def previous_listing_ids_hash(source_id):
        crawler.hash_reads.append(source_id)
        return None

    async def detail(job, base_url):
        crawler.opened.append(job["apply_url"])
        return dict(job, description="<p>Read from the job page.</p>", page_read=True)

    crawler._fetch_page = fetch_page
    crawler._saved_jobs_for_pages = saved_jobs_for_pages
    crawler._previous_listing_ids_hash = previous_listing_ids_hash
    crawler._previous_kept_row = lambda source_id: None
    crawler._previous_reader_name = lambda source_id: None
    crawler.enrich_job_from_detail_page = detail
    return crawler


def _listing(crawler, rows, report=None, reader="pageup", strategy=None):
    async def listing_jobs(html, careers_url):
        LISTING_READER.set(reader)
        LISTING_STRATEGY.set(strategy)
        return [dict(row) for row in rows], (dict(report) if report else None)

    crawler._listing_jobs = listing_jobs


def _crawl(crawler, run=None, source=SOURCE):
    async def go():
        with crawl_budget():
            return await crawler.crawl_source(dict(source), run)

    return asyncio.run(go())


# --- source types ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source_type, status, message",
    [
        ("rss", "warn", "RSS not yet implemented"),
        ("api", "warn", "API not yet implemented"),
        ("json", "warn", "API not yet implemented"),
        ("pdf", "failed", "Unknown source type: pdf"),
    ],
)
def test_only_html_is_crawled_here(crawler, source_type, status, message):
    result = _crawl(crawler, _Run(), dict(SOURCE, source_type=source_type))
    assert result == {"status": status, "message": message, "counts": EMPTY_COUNTS}
    assert crawler.fetched == []


def test_a_source_without_a_type_is_crawled_as_html(crawler):
    _listing(crawler, [])
    source = {key: value for key, value in SOURCE.items() if key != "source_type"}
    result = _crawl(crawler, _Run(), source)
    assert crawler.fetched == [CAREERS]
    assert (result["status"], result["message"]) == ("warn", "No jobs found")


# --- the first page --------------------------------------------------------------------------


def test_a_refused_first_page_is_logged_empty_with_its_stored_copy(crawler):
    recorded = []

    async def fetch_page(url):
        return 403, "<html>denied</html>", "HTTP 403"

    def record_raw_page(url, status, html, source_id):
        recorded.append((url, status, html, source_id))
        return 77

    crawler._fetch_page = fetch_page
    crawler.html_storage = object()
    crawler._record_raw_page = record_raw_page
    result = _crawl(crawler, _Run())
    assert result == {"status": "failed", "message": "Refused: HTTP 403",
                      "counts": dict(EMPTY_COUNTS, failed=0)}
    assert recorded == [(CAREERS, 403, "<html>denied</html>", "src-t1")]
    assert crawler.extraction_logger.extractions == [{
        "url": CAREERS, "status": "EMPTY", "source_id": "src-t1", "raw_page_id": 77,
        "reason": "Refused: HTTP 403", "job_count": 0,
    }]


def test_an_empty_first_page_is_not_stored(crawler):
    recorded = []

    async def fetch_page(url):
        return 0, "", "robots.txt forbids this address"

    crawler._fetch_page = fetch_page
    crawler.html_storage = object()
    crawler._record_raw_page = lambda *args: recorded.append(args) or 1
    result = _crawl(crawler, _Run())
    assert result["message"] == "Not fetched: robots.txt forbids this address"
    assert recorded == []
    assert crawler.extraction_logger.extractions[0]["raw_page_id"] is None


# --- errors ----------------------------------------------------------------------------------


def test_a_listing_reader_error_fails_the_crawl(crawler):
    async def listing_jobs(html, careers_url):
        raise RuntimeError("reader broke")

    crawler._listing_jobs = listing_jobs
    run = _Run()
    assert _crawl(crawler, run) == {"status": "failed", "message": "reader broke",
                                    "counts": EMPTY_COUNTS}
    assert run.saved == []


def test_a_crawl_without_its_run_fails_before_any_job_page_or_save(crawler):
    _listing(crawler, [_row(1), _row(2)])
    result = _crawl(crawler, run=None)
    assert result == {"status": "failed",
                      "message": "crawl_source needs the run that owns the source",
                      "counts": EMPTY_COUNTS}
    assert crawler.saved_reads == [] and crawler.opened == []


def test_a_job_page_error_keeps_the_listing_row(crawler):
    _listing(crawler, [_row(1), _row(2)])

    async def detail(job, base_url):
        crawler.opened.append(job["apply_url"])
        if job["apply_url"].endswith("2001-programme-officer"):
            raise RuntimeError("page broke")
        return dict(job, description="<p>Read.</p>", page_read=True)

    crawler.enrich_job_from_detail_page = detail
    run = _Run()
    result = _crawl(crawler, run)
    assert len(crawler.opened) == 2
    [saved] = run.saved
    assert [job["title"] for job in saved] == ["Programme Officer 1", "Programme Officer 2"]
    assert "description" not in saved[0]
    assert saved[1]["description"] == "<p>Read.</p>"
    assert result["counts"]["found"] == 2


def test_a_failed_saved_jobs_read_treats_every_row_as_new(crawler):
    _listing(crawler, [_row(1), _row(2), _row(3)])

    def saved_jobs_for_pages(source_id, token):
        raise RuntimeError("database away")

    crawler._saved_jobs_for_pages = saved_jobs_for_pages
    run = _Run()
    result = _crawl(crawler, run)
    assert len(crawler.opened) == 3
    assert len(run.saved[0]) == 3
    assert result["status"] == "ok"


# --- listing outcomes ------------------------------------------------------------------------


def test_a_complete_listing_is_ok_and_hands_its_report_to_the_finish(crawler):
    rows = [_row(1), _row(2)]
    report = complete_catalogue(2, pages=1, stop="no More Jobs link")
    _listing(crawler, rows, report, reader="pageup", strategy="cards")
    run = _Run()
    result = _crawl(crawler, run)

    assert result["status"] == "ok"
    assert result["message"] == "Found 2 jobs; listing complete: 1 page, expected 2"
    assert result["listing"] == report
    assert (result["listing_ids_hash"], result["listing_id_count"]) == \
        listing_ids_fingerprint(rows)
    assert result["valid"] == len(run.saved[0])
    assert result["counts"]["found"] == 2
    # Only a complete listing asks for the previous fingerprint; it did not match, so the
    # normal page plan ran and opened both new vacancies.
    assert crawler.hash_reads == ["src-t1"]
    assert crawler.saved_reads == [("src-t1", "run-t1")]
    assert len(crawler.opened) == 2

    [logged] = crawler.extraction_logger.extractions
    assert (logged["url"], logged["source_id"], logged["job_count"]) == (CAREERS, "src-t1", 2)
    fields = logged["extracted_fields"]
    assert fields["reader"] == "pageup"
    assert fields["strategy"] == "cards"
    assert (fields["listing_pages"], fields["listing_expected"], fields["listing_complete"],
            fields["listing_stop"]) == (1, 2, True, report["stop"])
    assert fields["sample_title"] == "Programme Officer 1"
    assert "early_stop" not in fields


def test_a_partial_listing_is_a_warning_and_asks_for_no_fingerprint(crawler):
    report = {"pages": 2, "expected": 9, "complete": False, "stop": "HTTP 500 on page 3"}
    _listing(crawler, [_row(1)], report)
    result = _crawl(crawler, _Run())
    assert result["status"] == "warn"
    assert result["message"].startswith(
        "Found 1 jobs; listing partial: 2 pages, expected 9, stopped: HTTP 500 on page 3")
    assert crawler.hash_reads == []


def _undp_rows():
    return [dict(_row(n), apply_url=f"https://jobs.undp.org/cj_view_job.cfm?cur_job_id={n}")
            for n in (1, 2, 3)]


def _not_in_turn(prefix, run_number=0):
    n = 0
    while rotation_bucket(f"{prefix}{n}") == run_number % ROTATION_CRAWLS:
        n += 1
    return f"{prefix}{n}"


def test_undp_rows_follow_the_page_plan(crawler):
    # C-4: no open-all for UNDP. A saved job with a description is read from its listing row,
    # one with a blank description has its page opened, and a new vacancy's page is opened.
    rows = [_row(n, host="jobs.undp.org") for n in (1, 2, 3)]
    saved = {
        link_key(rows[0]["apply_url"]): [saved_job(_not_in_turn("filled-"), None, hidden=False)],
        link_key(rows[1]["apply_url"]): [
            saved_job(_not_in_turn("blank-"), None, hidden=False, description_blank=True)],
    }

    def saved_jobs_for_pages(source_id, token):
        crawler.saved_reads.append((source_id, token))
        return saved, 0, None

    crawler._saved_jobs_for_pages = saved_jobs_for_pages
    _listing(crawler, rows)
    run = _Run()
    _crawl(crawler, run)
    assert crawler.saved_reads == [("src-t1", "run-t1")]
    assert sorted(crawler.opened) == sorted([rows[1]["apply_url"], rows[2]["apply_url"]])
    by_url = {job["apply_url"]: job for job in run.saved[0]}
    assert by_url[rows[0]["apply_url"]]["page_not_read"] is True
    assert "page_not_read" not in by_url[rows[1]["apply_url"]]


def test_legacy_undp_rows_that_admission_rejects_open_no_page(crawler):
    # The legacy listing's rows were opened every crawl and still never admitted.
    _listing(crawler, _undp_rows())
    _crawl(crawler, _Run())
    assert crawler.saved_reads == [("src-t1", "run-t1")]
    assert crawler.opened == []


def test_an_unchanged_complete_listing_stops_early_and_uses_the_page_plan(crawler):
    rows = _undp_rows()
    report = complete_catalogue(3, pages=1, stop="no More Jobs link")
    _listing(crawler, rows, report)
    same_hash, _ = listing_ids_fingerprint(rows)
    crawler._previous_listing_ids_hash = lambda source_id: same_hash
    result = _crawl(crawler, _Run())
    # The saved jobs are read and the page plan decides.
    assert crawler.saved_reads == [("src-t1", "run-t1")]
    assert result["message"].endswith("; early-stop: listing ids unchanged")
    assert result["status"] == "ok"
    assert crawler.extraction_logger.extractions[0]["extracted_fields"]["early_stop"] is True


@pytest.mark.parametrize(
    "pages, opened",
    [(SITES_WAF_LISTING_PAGE_SKIP - 1, 2), (SITES_WAF_LISTING_PAGE_SKIP, 0)],
)
def test_a_long_sites_walk_skips_the_job_pages(crawler, pages, opened):
    report = {"pages": pages, "expected": 5, "complete": False, "stop": "page cap"}
    _listing(crawler, [_row(1), _row(2)], report, reader="sites-engine")
    run = _Run()
    result = _crawl(crawler, run)
    assert len(crawler.opened) == opened
    assert len(run.saved[0]) == 2
    skipped = f"; job pages skipped: Sites WAF volume ({pages} listing pages)"
    assert (skipped in result["message"]) is (opened == 0)


def test_another_reader_with_a_long_walk_still_opens_its_job_pages(crawler):
    report = {"pages": 12, "expected": 5, "complete": False, "stop": "page cap"}
    _listing(crawler, [_row(1), _row(2)], report, reader="pageup")
    result = _crawl(crawler, _Run())
    assert len(crawler.opened) == 2
    assert "Sites WAF" not in result["message"]


# --- an own-site careers page with a pager ---------------------------------------------------


def test_an_own_site_careers_page_is_read_from_page_one_only(crawler, monkeypatch):
    pages = {CAREERS: (FIXTURES / "careers_page1.html").read_text(encoding="utf-8")}
    fetched = []

    async def fetch_url(url, **kwargs):
        fetched.append(url)
        return FetchResult(200, {"content-type": "text/html"}, pages[url].encode(), url)

    monkeypatch.setattr(simple_crawler, "fetch_url", fetch_url)
    del crawler._fetch_page  # the real first-page fetch, over the fake wire
    run = _Run()
    result = _crawl(crawler, run)

    # The general reader reads one page; the pager's page 2 and 3 are not requested.
    assert fetched == [CAREERS]
    assert result["status"] == "warn"
    assert result["listing"] == {"pages": 1, "expected": 7, "complete": False,
                                 "stop": "showing 1 to 3 of 7, pager not followed"}
    assert result["message"].startswith(
        "Found 3 jobs; listing partial: 1 page, expected 7, stopped: "
        "showing 1 to 3 of 7, pager not followed")
    assert result["counts"]["found"] == 3
    [saved] = run.saved
    assert [job["apply_url"] for job in saved] == [
        "https://relief.example/careers/vacancies/1041-programme-manager-education",
        "https://relief.example/careers/vacancies/1042-finance-officer",
        "https://relief.example/careers/vacancies/1043-logistics-coordinator",
    ]
    assert sorted(crawler.opened) == sorted(job["apply_url"] for job in saved)
    fields = crawler.extraction_logger.extractions[0]["extracted_fields"]
    assert (fields["reader"], fields["strategy"]) == ("general", "selector-links")


def test_the_own_site_second_page_reads_on_its_own(crawler):
    html = (FIXTURES / "careers_page2.html").read_text(encoding="utf-8")
    jobs = crawler.extract_jobs_from_html(html, f"{CAREERS}?page=2")
    assert sorted(job["apply_url"].rsplit("/", 1)[1].split("-", 1)[0] for job in jobs) == [
        "1044", "1045", "1046"]


# --- walk caps -------------------------------------------------------------------------------


def test_an_icims_walk_stops_at_its_page_cap(crawler, monkeypatch):
    def page_sync(html, page_url):
        n = int(html.split("-")[1])
        return types.SimpleNamespace(
            is_plain=True, link_count=1, skipped=False, page_of=(n, 99), has_next=True,
            next_url=f"https://careers-example.icims.com/jobs/search?pr={n}",
            jobs=[{"title": f"Officer {n}",
                   "apply_url": f"https://careers-example.icims.com/jobs/{n}/officer/job"}],
        )

    asked = []

    async def fetch(url):
        asked.append(url)
        return 200, f"page-{int(url.rsplit('=', 1)[1]) + 1}", ""

    monkeypatch.setattr(simple_crawler, "_icims_page_sync", page_sync)
    jobs, report = asyncio.run(crawler._icims_listing_jobs(
        "page-1", "https://careers-example.icims.com/jobs/search", fetch=fetch))
    assert simple_crawler._ICIMS_PAGE_CAP == 30
    assert len(asked) == 29
    assert len(jobs) == 30
    assert report == {"pages": 30, "expected": 30, "complete": False, "stop": "page cap 30"}


def test_walk_caps():
    assert simple_crawler._PAGEUP_PAGE_CAP == 30
    assert simple_crawler._PAGEUP_PAGE_ITEMS == 100
    assert simple_crawler._SUCCESSFACTORS_PAGE_CAP == 30
    assert simple_crawler._ICIMS_PAGE_CAP == 30
