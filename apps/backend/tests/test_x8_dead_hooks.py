"""X-8: the dead crawler hooks, metrics.py and prometheus-client are gone; crawls are unchanged.

The first part is a characterisation of SimpleCrawler.crawl_source with the real RunHandle, the
real save_jobs and the real persist_candidate over a fake cursor. Saved jobs, identity keys and
crawl results are compared with the values recorded on 01ce53d6, before X-8
(tests/fixtures/x8_crawl_parity.json). The second part guards the removals.
No network, no database.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from contracts import identity
from contracts.d7 import set_d7_columns_ready_for_tests
from contracts.duplicate_metrics import load_duplicate_mail_lines
from contracts.organisations import set_organisation_id_columns_ready_for_tests
from contracts.outbound import crawl_budget
from core.extraction_logger import ExtractionLogger
from crawler_v2 import simple_crawler
from crawler_v2.api_crawler import SimpleAPICrawler
from crawler_v2.listing_completeness import complete_catalogue
from crawler_v2.rss_crawler import SimpleRSSCrawler
from crawler_v2.run_handle import RunHandle
from crawler_v2.simple_crawler import LISTING_READER, SimpleCrawler

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
RECORDED = json.loads((FIXTURES / "x8_crawl_parity.json").read_text(encoding="utf-8"))
DB_URL = "postgresql://unused@127.0.0.1/none"
CAREERS = "https://relief.example/careers/vacancies"
SOURCE = {"id": "src-x8", "org_name": "Example Relief", "careers_url": CAREERS,
          "source_type": "html"}
DESCRIPTION = "<p>The officer leads the programme with partners in the field.</p>"


class _Logger:
    def __init__(self):
        self.extractions = []

    def log_extraction(self, **kwargs):
        self.extractions.append(kwargs)

    def log_failed_insert(self, **kwargs):
        pass


class _Cursor:
    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.statements.append((sql, params))

    def fetchall(self):
        return []

    def fetchone(self):
        return None


class _Connection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    for name in ("EXTRACTION_GLOBAL_HEURISTICS", "EXTRACTION_USE_NEW_EXTRACTOR",
                 "EXTRACTION_ROLLOUT_PERCENT"):
        monkeypatch.delenv(name, raising=False)
    set_d7_columns_ready_for_tests(False)
    set_organisation_id_columns_ready_for_tests(False)
    monkeypatch.setattr(simple_crawler, "confirm_running", lambda *args, **kwargs: None)
    monkeypatch.setattr(simple_crawler, "commit_and_schedule", lambda *args, **kwargs: None)
    yield
    set_d7_columns_ready_for_tests(None)
    set_organisation_id_columns_ready_for_tests(None)


@pytest.fixture
def saved(monkeypatch):
    """Every candidate handed to the writer, with the identity key its INSERT carried."""
    cursor = _Cursor()
    records = []
    real = simple_crawler.persist_candidate

    def recording(cur, candidate, **kwargs):
        start = len(cursor.statements)
        snapshot = dict(candidate)
        outcome = real(cur, candidate, **kwargs)
        digest = identity.write_key(snapshot["title"], snapshot["apply_url"],
                                    kwargs.get("reference"), heuristics=kwargs["heuristics"])
        inserts = [params for sql, params in cursor.statements[start:]
                   if sql.lstrip().upper().startswith("INSERT")]
        assert any(digest in list(params) for params in inserts), "identity hash not inserted"
        records.append({"candidate": snapshot, "canonical_hash": digest, "outcome": outcome,
                        "careers_url": kwargs.get("careers_url")})
        return outcome

    monkeypatch.setattr(simple_crawler, "persist_candidate", recording)
    monkeypatch.setattr(SimpleCrawler, "_get_db_conn", lambda self: _Connection(cursor))
    monkeypatch.setattr(ExtractionLogger, "log_failed_insert", lambda self, **kwargs: None)
    return records


def _crawler(html):
    crawler = SimpleCrawler(DB_URL, store_html=False)
    crawler.quality_scorer = None
    crawler.extraction_logger = _Logger()

    async def fetch_page(url):
        return 200, html, ""

    async def detail(job, base_url):
        return dict(job, description=DESCRIPTION, page_read=True)

    crawler._fetch_page = fetch_page
    crawler._saved_jobs_for_pages = lambda source_id, token: ({}, 0, None)
    crawler._previous_listing_ids_hash = lambda source_id: None
    crawler._previous_kept_row = lambda source_id: None
    crawler._previous_reader_name = lambda source_id: None
    crawler.enrich_job_from_detail_page = detail
    return crawler


def _crawl(crawler):
    async def go():
        with crawl_budget():
            return await crawler.crawl_source(dict(SOURCE), RunHandle("run-x8", "src-x8"))

    return asyncio.run(go())


def _assert_recorded(name, crawler, saved):
    result = _crawl(crawler)
    [logged] = crawler.extraction_logger.extractions
    observed = {
        "result": result,
        "saved": saved,
        "logged": {"status": logged["status"], "reason": logged["reason"],
                   "job_count": logged["job_count"], "fields": logged["extracted_fields"]},
    }
    for part in ("result", "saved", "logged"):
        assert observed[part] == RECORDED[name][part], part


def _own_site():
    # Far-future deadlines, so the recorded result does not age.
    html = (FIXTURES / "own_site" / "careers_page1.html").read_text(encoding="utf-8")
    return html.replace("2027-", "2099-")


JSON_LD = '<html><head><script type="application/ld+json">' + json.dumps({"@graph": [
    {"@type": "JobPosting", "title": "Health Adviser",
     "url": f"{CAREERS}/2001-health-adviser?utm_source=feed",
     "jobLocation": {"address": {"addressLocality": "Nairobi", "addressCountry": "KE"}},
     "validThrough": "2099-03-01", "employmentType": "FULL_TIME"},
    {"@type": "JobPosting", "title": "Grants Manager",
     "url": f"{CAREERS}/2002-grants-manager/",
     "jobLocation": "Dakar, Senegal"},
]}) + "</script></head><body></body></html>"

TABLE = f"""<html><body><main><table>
<tr><th>Position</th><th>Duty station</th><th>Closing</th></tr>
<tr><td><a href="{CAREERS}/3001-finance-manager">Senior Finance Manager</a></td>
<td>Juba, South Sudan</td><td>2099-04-01</td></tr>
<tr><td><a href="{CAREERS}/3002-wash-engineer">WASH Engineer</a></td>
<td>Amman, Jordan</td><td>2099-05-01</td></tr>
</table></main></body></html>"""

EMPTY = "<html><body><p>No vacancies today.</p></body></html>"


# --- characterisation: the same before and after X-8 ------------------------------------------


@pytest.mark.parametrize("name", ["own_site", "json_ld", "table", "empty"])
def test_real_listing_crawls_save_and_report_as_before(saved, name):
    html = {"own_site": _own_site(), "json_ld": JSON_LD, "table": TABLE, "empty": EMPTY}[name]
    _assert_recorded(name, _crawler(html), saved)


def test_a_complete_listing_saves_referenced_jobs_as_before(saved):
    crawler = _crawler("<html><body><ul><li>listing</li></ul></body></html>")

    async def listing_jobs(html, careers_url):
        LISTING_READER.set("pageup")
        rows = [{"title": f"Programme Officer {n}",
                 "apply_url": f"{CAREERS}/{4000 + n}-programme-officer",
                 "location_raw": "Nairobi, Kenya", "reference": f"REF-{n}"} for n in (1, 2)]
        rows.append({"title": "Ab", "apply_url": f"{CAREERS}/4003-x",
                     "location_raw": "Nairobi, Kenya", "admitted": True})
        return rows, complete_catalogue(3, pages=1, stop="no More Jobs link")

    crawler._listing_jobs = listing_jobs
    _assert_recorded("pageup", crawler, saved)


def test_link_heuristics_read_as_before():
    crawler = SimpleCrawler(DB_URL, store_html=False)
    links = crawler._extract_from_links(BeautifulSoup(_own_site(), "html.parser"), CAREERS)
    assert links == RECORDED["links"]


def test_link_heuristics_strip_tracking_parameters():
    crawler = SimpleCrawler(DB_URL, store_html=False)
    path = "/careers/vacancies/5001-finance-officer"
    html = (f'<ul class="vacancy-list"><li><a href="{path}?utm_source=x">'
            'Finance Officer</a></li></ul>')
    [job] = crawler._extract_from_links(BeautifulSoup(html, "html.parser"), CAREERS)
    assert job["apply_url"] == f"https://relief.example{path}"


def test_link_heuristics_drop_a_scored_mailto_link():
    crawler = SimpleCrawler(DB_URL, store_html=False)
    soup = BeautifulSoup('<ul><li><a href="mailto:jobs@relief.example">Finance Officer</a></li>'
                         '<li><a href="/careers/vacancies/5002-po">Programme Officer</a></li></ul>',
                         "html.parser")
    scored = [(link, 5.0, {}) for link in soup.find_all("a")]
    crawler._filter_and_score_job_links = lambda *args, **kwargs: scored
    jobs = crawler._extract_from_links(soup, CAREERS)
    assert [job["apply_url"] for job in jobs] == [f"{CAREERS}/5002-po"]


@pytest.mark.parametrize("crawler_type", [SimpleCrawler, SimpleRSSCrawler, SimpleAPICrawler])
def test_every_crawler_saves_with_the_same_result_and_key(saved, crawler_type):
    crawler = crawler_type(DB_URL)
    url = CAREERS + "/22-po?utm_source=x"
    jobs = [{"title": "Ab", "apply_url": CAREERS + "/1-x"},
            {"title": "Programme Officer", "apply_url": url, "admitted": True}]
    counts = crawler.save_jobs(jobs, "src-x8", "Example Relief", run_token="run-x8")
    created = counts.pop("created_ids")
    assert len(created) == 1
    assert counts == RECORDED["direct"]
    [record] = saved
    assert record["canonical_hash"] == RECORDED["direct_canonical_hash"]
    assert record["canonical_hash"] == identity.algorithm_b("Programme Officer", url)
    assert record["canonical_hash"] != identity.algorithm_a("Programme Officer", url)


def test_identity_keys_are_byte_identical():
    assert identity.write_key(
        "Programme Officer", "https://Example.org/jobs/1/?utm_source=x#top", "REF-1",
    ) == "6ecca0942930564b31030f1b5d3eacc9"
    assert identity.write_key(
        "Programme Officer", "https://example.org/jobs/1",
    ) == "534618b6e994bde00d08cd0bead39fbd"
    assert identity.write_key(
        "Programme Officer", "https://Example.org/jobs/1/?utm_source=x#top", "REF-1",
        heuristics=False,
    ) == "ce14f3d9686560df4b99d94e69fc6c8c"
    assert SimpleCrawler(DB_URL, store_html=False).use_global_heuristics is True


def test_the_duplicate_mail_has_no_heuristics_line():
    assert load_duplicate_mail_lines(_Cursor()) == [
        "Duplicate rate (org+title+place, open):",
        "  (none above 3%)",
    ]


# --- removal guards ---------------------------------------------------------------------------

X8_DELETED = (
    "metrics.py",
    "scripts/check_insert_failure_rate.py",
    "core/rollout_config.py",
    "config/integrations.yaml",
    "pipeline/__init__.py",
    "pipeline/integration.py",
    "pipeline/extractor.py",
    "pipeline/classifier.py",
    "pipeline/jsonld.py",
    "pipeline/heuristics.py",
    "pipeline/ai_fallback.py",
    "pipeline/snapshot.py",
    "pipeline/db_insert.py",
)


def test_x8_files_stay_deleted():
    back = [relative for relative in X8_DELETED if (ROOT / relative).exists()]
    assert not back, back
    assert not (REPO / "tests" / "test_metrics.py").exists()
    pipeline = ROOT / "pipeline"
    assert not pipeline.is_dir() or not list(pipeline.rglob("*.py"))


@pytest.mark.parametrize("name", ["requirements.in", "requirements.txt", "requirements-test.txt"])
def test_prometheus_client_is_not_a_dependency(name):
    assert "prometheus" not in (ROOT / name).read_text(encoding="utf-8").lower()


_EXTRACTION_ENV_READ = re.compile(
    r"""\b(?:getenv|environb?(?:\s*\.\s*(?:get|__getitem__|pop|setdefault))?)\s*[(\[]\s*"""
    r"""[rbuf]*["']EXTRACTION_"""
)


def test_dead_crawler_hooks_stay_removed():
    source = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    for hook in ("from metrics import", "rollout_config", "PipelineAdapter", "use_new_extractor",
                 "shadow_mode", "_get_canonical_hash", "_validate_sql_construction"):
        assert hook not in source, hook
    assert not _EXTRACTION_ENV_READ.search(source)
    parameters = inspect.signature(SimpleCrawler.__init__).parameters
    assert list(parameters) == ["self", "db_url", "store_html"]
    assert parameters["store_html"].kind is inspect.Parameter.KEYWORD_ONLY


def test_global_heuristics_is_a_constant(monkeypatch):
    assert getattr(identity, "EXTRACTION_GLOBAL_HEURISTICS", None) is True
    monkeypatch.setenv("EXTRACTION_GLOBAL_HEURISTICS", "false")
    title, url = "Programme Officer", "https://Example.org/jobs/1/?utm_source=x#top"
    expected = identity.algorithm_b(title, url)
    assert expected != identity.algorithm_a(title, url)
    assert identity.write_key(title, url) == expected
    assert SimpleCrawler(DB_URL, store_html=False).use_global_heuristics is True
    assert len(load_duplicate_mail_lines(_Cursor())) == 2
    for relative in ("crawler_v2/simple_crawler.py", "contracts/identity.py",
                     "contracts/duplicate_metrics.py"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert not _EXTRACTION_ENV_READ.search(text), relative
