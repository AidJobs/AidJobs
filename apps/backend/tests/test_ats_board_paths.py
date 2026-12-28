"""T-1 safety net: ATS boards read end to end through the orchestrator's API path.

A synthetic 600-job Workday board and a synthetic Greenhouse board go through
CrawlerOrchestrator.crawl_source -> SimpleAPICrawler -> the reader -> run.save, with the real
crawl budget and fetch policy. Only the wire is faked (contracts.outbound._hop for Workday,
crawler_v2.api_crawler.fetch_url for Greenhouse) and the policy's clock is a counter, so the
budget arithmetic runs in milliseconds. No network, no database.

The Workday case documents today's budget behaviour: in one 10-minute crawl budget the shared
Workday host group (4 requests per 120 s) lets 20 pages through, so a 600-job board saves 400
jobs and reports the listing partial. The owner parked any change to that budget; a change
must update these numbers on purpose.
"""
from __future__ import annotations

import asyncio
import json
import time
import types
from collections import OrderedDict
from pathlib import Path

import pytest

import contracts.outbound as outbound
from contracts.outbound import (
    CRAWL_REQUEST_BUDGET,
    CRAWL_TIME_BUDGET_SECONDS,
    HOST_GROUP_LIMITS,
    MAX_HOST_WAIT_SECONDS,
    FetchResult,
)
from contracts.reader import Request, Response
from crawler_v2 import api_crawler as api_module
from crawler_v2.job_pages import link_key, saved_job
from crawler_v2.readers import WorkdayReader
from crawler_v2.workday import WORKDAY_PAGE_CAP, WORKDAY_PAGE_LIMIT
from orchestrator import CrawlerOrchestrator

FIXTURES = Path(__file__).parent / "fixtures"
# Read at import, before the shared test setup turns spacing off for each test.
PRODUCTION_SPACING = outbound.HOST_SPACING_SECONDS

WORKDAY_BOARD = "https://examplengo.wd1.myworkdayjobs.com/External"
WORKDAY_SEARCH = "https://examplengo.wd1.myworkdayjobs.com/wday/cxs/examplengo/External/jobs"
GREENHOUSE_BOARD = "https://job-boards.greenhouse.io/examplerelief"
GREENHOUSE_LIST = "https://boards-api.greenhouse.io/v1/boards/examplerelief/jobs?content=true"


def _fixture(*parts):
    return (FIXTURES.joinpath(*parts)).read_text(encoding="utf-8")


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
        return {"inserted": 0, "updated": 0, "skipped": 0, "failed": 0, "observed": 0}


def _orchestrator(saved=None):
    orch = CrawlerOrchestrator("postgresql://unused@127.0.0.1/none")
    api = orch.api_crawler
    api.extraction_logger = _Logger()
    api.quality_scorer = None
    api._previous_kept_row = lambda source: None
    api._previous_reader_name = lambda source: None
    api.saved_reads = []

    def saved_jobs_for_reader(source_id):
        api.saved_reads.append(source_id)
        return saved or {}, 0, None

    api._saved_jobs_for_reader = saved_jobs_for_reader
    return orch


# --- Workday: 600 jobs -----------------------------------------------------------------------


class _PinnedMonotonic:
    """Stands in for the time module inside contracts.outbound: monotonic() reads the test's
    counter; every other attribute is the real time module's."""

    def __init__(self, clock):
        self._clock = clock

    def monotonic(self):
        return self._clock["now"]

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def workday_wire(monkeypatch):
    """The real fetch policy with production spacing, a counter for its clock and a fake wire
    answering Workday search POSTs from the 600-job fixture."""
    board = json.loads(_fixture("workday", "board_600.json"))
    clock = {"now": 1000.0}
    sent = []

    async def sleep(seconds):
        clock["now"] += seconds

    async def hop(url, method, headers, timeout, max_bytes, resolver, backends, pools,
                  dns_timeout, body=b"", refuse_redirect=False):
        payload = json.loads(body or b"{}")
        sent.append((url, method, payload, clock["now"]))
        offset, limit = payload["offset"], payload["limit"]
        page = {"total": board["total"], "jobPostings": board["jobPostings"][offset:offset + limit]}
        return 200, {"content-type": "application/json"}, json.dumps(page).encode(), None

    monkeypatch.setattr(outbound, "time", _PinnedMonotonic(clock))
    monkeypatch.setattr(outbound, "_sleep", sleep)
    monkeypatch.setattr(outbound, "_hop", hop)
    monkeypatch.setattr(outbound, "HOST_SPACING_SECONDS", PRODUCTION_SPACING)
    monkeypatch.setattr(outbound, "_group_hits", {})
    monkeypatch.setattr(outbound, "_last_answer", OrderedDict())
    return types.SimpleNamespace(board=board, clock=clock, sent=sent)


def test_the_budget_numbers_this_file_depends_on():
    assert PRODUCTION_SPACING == 5.0
    assert HOST_GROUP_LIMITS["workday"] == (4, 120.0)
    assert MAX_HOST_WAIT_SECONDS == 120.0
    assert CRAWL_TIME_BUDGET_SECONDS == 600
    assert CRAWL_REQUEST_BUDGET == 100
    assert (WORKDAY_PAGE_LIMIT, WORKDAY_PAGE_CAP) == (20, 50)


def test_the_600_job_fixture_is_what_the_tests_assume():
    board = json.loads(_fixture("workday", "board_600.json"))
    assert board["total"] == 600
    refs = [item["bulletFields"][0] for item in board["jobPostings"]]
    assert len(refs) == len(set(refs)) == 600


def test_a_600_job_workday_board_saves_400_inside_one_crawl_budget(workday_wire):
    orch = _orchestrator()
    run = _Run()
    source = {"id": "wd-600", "org_name": "Example NGO", "careers_url": WORKDAY_BOARD,
              "source_type": "api"}
    result = asyncio.run(orch.crawl_source(source, run))

    # Twenty search POSTs, 20 rows each, offsets 0..380: five rounds of the group's four
    # requests, each round 120 s after the last, with 5 s spacing inside a round.
    assert len(workday_wire.sent) == 20
    assert {(url, method) for url, method, _, _ in workday_wire.sent} == {(WORKDAY_SEARCH, "POST")}
    assert [payload["offset"] for _, _, payload, _ in workday_wire.sent] == list(range(0, 400, 20))
    assert {payload["limit"] for _, _, payload, _ in workday_wire.sent} == {WORKDAY_PAGE_LIMIT}
    started = workday_wire.sent[0][3]
    stamps = [at - started for _, _, _, at in workday_wire.sent]
    assert stamps[:5] == pytest.approx([0.0, 5.0, 10.0, 15.0, 120.0], abs=0.1)
    assert stamps[-1] == pytest.approx(495.0, abs=0.1)
    # The 21st page would wait past what is left of the 600 s budget, so the group refuses it.

    assert result["status"] == "warn"
    assert result["listing"] == {"pages": 21, "expected": 600, "complete": False,
                                 "stop": "shared host budget wait"}
    assert result["message"].startswith(
        "Found 400 jobs; listing partial: 21 pages, expected 600, stopped: shared host budget wait"
    )
    assert result["counts"]["found"] == 400
    assert result["valid"] == 400
    assert result["listing_id_count"] == 400
    assert "refused" not in result and "failure_class" not in result

    [saved] = run.saved
    assert len(saved) == 400
    assert saved[0]["apply_url"] == (
        "https://examplengo.wd1.myworkdayjobs.com/External/job/Dakar-Senegal/"
        "Finance-Assistant-001_JR100001"
    )
    assert saved[-1]["reference"] == "JR100400"
    assert all(job["record_class"] == "api" for job in saved)
    # "Posted 3 Days Ago" is relative text: no calendar day is invented from it.
    assert not any("posted_on" in job for job in saved)
    assert orch.api_crawler.extraction_logger.failed == []
    # Workday downloads no details, so the crawl does not read the saved jobs (C-4).
    assert orch.api_crawler.saved_reads == []


def test_the_same_board_read_without_a_budget_completes_in_30_pages():
    board = json.loads(_fixture("workday", "board_600.json"))
    asked = []

    def page(offset):
        rows = board["jobPostings"][offset:offset + WORKDAY_PAGE_LIMIT]
        return Response(200, json.dumps({"total": 600, "jobPostings": rows}),
                        content_type="application/json")

    async def fetch(request: Request) -> Response:
        asked.append(request.json_body["offset"])
        return page(request.json_body["offset"])

    result = asyncio.run(WorkdayReader().read(page(0), {"careers_url": WORKDAY_BOARD}, fetch=fetch))
    assert len(result.jobs) == 600
    assert asked == list(range(20, 600, 20))
    report = result.report()
    assert report["complete"] is True
    assert report["expected"] == 600
    assert report["pages"] == 30


def test_a_board_bigger_than_the_page_cap_stops_at_50_pages():
    def posting(n):
        return {"title": f"Programme Officer {n:04d}",
                "externalPath": f"/job/Nairobi-Kenya/Programme-Officer-{n:04d}_JR{n:06d}",
                "locationsText": "Nairobi, Kenya", "postedOn": "Posted Today",
                "bulletFields": [f"JR{n:06d}"]}

    def page(offset):
        rows = [posting(n) for n in range(offset, min(offset + WORKDAY_PAGE_LIMIT, 1200))]
        return Response(200, json.dumps({"total": 1200, "jobPostings": rows}),
                        content_type="application/json")

    asked = []

    async def fetch(request):
        asked.append(request.json_body["offset"])
        return page(request.json_body["offset"])

    result = asyncio.run(WorkdayReader().read(page(0), {"careers_url": WORKDAY_BOARD}, fetch=fetch))
    assert len(asked) == WORKDAY_PAGE_CAP - 1
    assert len(result.jobs) == 1000
    report = result.report()
    assert report["complete"] is False
    assert report["expected"] == 1200
    assert report["pages"] == WORKDAY_PAGE_CAP
    assert report["stop"] == "page cap 50"


# --- Greenhouse ------------------------------------------------------------------------------


@pytest.fixture
def greenhouse_wire(monkeypatch):
    listing = _fixture("greenhouse", "board_examplerelief.json")
    detail = _fixture("greenhouse", "board_examplerelief_job_7102.json")
    sent = []

    async def fetch_url(url, **kwargs):
        sent.append(url)
        if url == GREENHOUSE_LIST:
            return FetchResult(200, {"content-type": "application/json"}, listing.encode(), url)
        if url.endswith("/jobs/7102"):
            return FetchResult(200, {"content-type": "application/json"}, detail.encode(), url)
        return FetchResult(404, {}, b"", url)

    monkeypatch.setattr(api_module, "fetch_url", fetch_url)
    return sent


def test_a_greenhouse_board_saves_its_titled_jobs_and_dates_the_undated_one(greenhouse_wire):
    orch = _orchestrator()
    run = _Run()
    source = {"id": "gh-1", "org_name": "Example Relief", "careers_url": GREENHOUSE_BOARD,
              "source_type": "api"}
    result = asyncio.run(orch.crawl_source(source, run))

    # One listing request, then one detail request, only for the job with no publish date.
    assert greenhouse_wire == [
        GREENHOUSE_LIST,
        "https://boards-api.greenhouse.io/v1/boards/examplerelief/jobs/7102",
    ]
    [saved] = run.saved
    assert [job["reference"] for job in saved] == ["7101", "7102", "7103"]
    assert [job["apply_url"] for job in saved] == [
        f"{GREENHOUSE_BOARD}/jobs/{ref}" for ref in ("7101", "7102", "7103")]
    assert [job["posted_on"] for job in saved] == ["2026-11-20", "2026-11-25", "2026-11-28"]
    assert all(job["record_class"] == "api" and job["description"] for job in saved)

    # The untitled fourth row is dropped, so the stated total of 4 is not reached.
    assert result["status"] == "warn"
    assert result["listing"] == {"pages": 1, "expected": 4, "complete": False,
                                 "stop": "fewer rows than stated"}
    assert result["counts"]["found"] == 3
    assert result["valid"] == 3
    assert result["listing_id_count"] == 3
    assert "refused" not in result
    assert orch.api_crawler.saved_reads == ["gh-1"]


# --- the API crawler's saved-jobs read (C-4), with a fake connection ---------------------------


class _Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.statements.append((" ".join(sql.split()), params))
        if self.conn.fail:
            raise RuntimeError("query failed")

    def fetchall(self):
        return self.conn.answers.pop(0)

    def fetchone(self):
        return self.conn.answers.pop(0)


class _Conn:
    def __init__(self, *answers, fail=False):
        self.answers = list(answers)
        self.fail = fail
        self.statements = []
        self.rolled_back = 0
        self.closed = 0

    def cursor(self):
        return _Cursor(self)

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed += 1


def test_the_saved_jobs_read_answers_by_link_with_title_and_flags_never_the_description():
    from datetime import date, datetime

    from crawler_v2.api_crawler import SimpleAPICrawler
    from crawler_v2.job_pages import BLANK_DESC_ENRICH_RUN_KIND, STRIP_WHITESPACE

    conn = _Conn(
        [
            (11, "https://x.csod.com/ux/ats/careersite/2/home/requisition/1?c=x", "Officer",
             date(2027, 1, 31), None, True, False, 2400),
            (12, "https://x.csod.com/ux/ats/careersite/2/home/requisition/1?c=x", "Officer",
             None, datetime(2026, 12, 1), False, True, None),
            (13, "https://x.csod.com/ux/ats/careersite/2/home/requisition/2?c=x", None,
             None, None, None, None, None),
        ],
        (17, date(2026, 12, 28)),
    )
    api = SimpleAPICrawler("postgresql://unused@127.0.0.1/none")
    api._get_db_conn = lambda: conn
    saved, turn, day = api._saved_jobs_for_reader(42)
    first = link_key("https://x.csod.com/ux/ats/careersite/2/home/requisition/1?c=x")
    second = link_key("https://x.csod.com/ux/ats/careersite/2/home/requisition/2?c=x")
    assert saved == {
        first: [
            saved_job(11, date(2027, 1, 31), hidden=False, description_blank=False,
                      title="Officer", has_posted_on=True, description_chars=2400),
            saved_job(12, None, hidden=True, description_blank=True, title="Officer",
                      has_posted_on=False),
        ],
        second: [saved_job(13, None, hidden=False, description_blank=False, title=None)],
    }
    assert (turn, day) == (17, date(2026, 12, 28))
    timeout, jobs_sql, count_sql = conn.statements
    assert timeout == ("SET LOCAL statement_timeout = '30s'", None)
    assert jobs_sql == (
        "SELECT id, apply_url, title, deadline, deleted_at, "
        "posted_on IS NOT NULL AS has_posted_on, "
        "(description IS NULL OR btrim(description, %s) = '') AS description_blank, "
        "char_length(btrim(description, %s)) AS description_chars "
        "FROM jobs WHERE source_id = %s",
        (STRIP_WHITESPACE, STRIP_WHITESPACE, "42"),
    )
    # Only whether the description is blank and its length: never its text.
    assert "description," not in jobs_sql[0].replace("btrim(description,", "")
    assert count_sql == (
        "SELECT COUNT(*), CURRENT_DATE FROM crawl_logs WHERE source_id = %s"
        " AND (run_kind IS NULL OR run_kind <> %s)",
        ("42", BLANK_DESC_ENRICH_RUN_KIND),
    )
    assert (conn.rolled_back, conn.closed) == (1, 1)


def test_the_saved_jobs_read_closes_on_error_and_raises():
    from crawler_v2.api_crawler import SimpleAPICrawler

    conn = _Conn(fail=True)
    api = SimpleAPICrawler("postgresql://unused@127.0.0.1/none")
    api._get_db_conn = lambda: conn
    with pytest.raises(RuntimeError):
        api._saved_jobs_for_reader("s")
    assert conn.closed == 1


def test_a_greenhouse_job_saved_with_its_posting_date_is_not_downloaded_again(greenhouse_wire):
    saved = {link_key(f"{GREENHOUSE_BOARD}/jobs/7102"): [
        saved_job("stored-7102", None, hidden=False, title="Logistics Officer",
                  has_posted_on=True)]}
    orch = _orchestrator(saved)
    run = _Run()
    source = {"id": "gh-1", "org_name": "Example Relief", "careers_url": GREENHOUSE_BOARD,
              "source_type": "api"}
    result = asyncio.run(orch.crawl_source(source, run))

    # Only the listing request: the undated job is saved with its posting date (C-4).
    assert greenhouse_wire == [GREENHOUSE_LIST]
    [saved_rows] = run.saved
    assert [job["reference"] for job in saved_rows] == ["7101", "7102", "7103"]
    # The row carries no posting day, so the save leaves the stored one in place.
    assert "posted_on" not in saved_rows[1]
    assert saved_rows[1]["description"]
    assert result["counts"]["found"] == 3
