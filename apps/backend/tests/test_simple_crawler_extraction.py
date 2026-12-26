"""T-1 safety net: simple_crawler's pure helpers, rule-based extraction strategies and the
read-only database helpers the crawl uses (with fake connections).

These pin what the functions return today so the planned file split can move them without
changing an answer. Deadline parsing itself is covered by test_deadline_parsing.py; here only
the strategies' use of it is checked. No network, no database.
"""
from __future__ import annotations

import contextvars
import json
import types
from datetime import date, datetime

import pytest
from bs4 import BeautifulSoup

from crawler_v2 import simple_crawler
from crawler_v2.job_pages import (
    BLANK_DESC_ENRICH_RUN_KIND,
    STRIP_WHITESPACE,
    link_key,
    saved_job,
)
from crawler_v2.simple_crawler import (
    LISTING_STRATEGY,
    SimpleCrawler,
    _budget_stop_text,
    _employer_region,
    _first_row_per_link,
    _has_more_link,
    _iso_calendar_date,
    _more_jobs_remaining,
    _next_listing_page,
    _plain_number,
    _policy_stop,
    _stop_text,
)

BASE = "https://relief.example/careers/"


@pytest.fixture
def crawler():
    crawler = SimpleCrawler("")
    crawler.use_global_heuristics = False
    crawler.strategy_selector = None
    return crawler


def _soup(html):
    return BeautifulSoup(html, "html.parser")


# --- small helpers ---------------------------------------------------------------------------


def test_first_row_per_link_keeps_the_first_row_for_each_exact_link():
    rows = [{"apply_url": "https://a.example/1", "n": 1},
            {"apply_url": "https://a.example/1", "n": 2},
            {"apply_url": "https://a.example/1/", "n": 3}, {"n": 4}, {"n": 5}]
    assert [row["n"] for row in _first_row_per_link(rows)] == [1, 3, 4]


def test_employer_region_prefers_the_structured_region_then_the_published_place():
    assert _employer_region({"structured_region": "  CA ", "published_place": {"region": "NY"}}) \
        == "CA"
    assert _employer_region({"structured_region": " ", "published_place": {"region": " NY "}}) \
        == "NY"
    assert _employer_region({"published_place": "New York"}) is None
    assert _employer_region({"structured_region": 7}) is None
    assert _employer_region({}) is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2027-01-31", (True, "2027-01-31")),
        ("2027-01-31T23:59:00+05:30", (True, "2027-01-31")),
        ("2027-01-31 08:00", (True, "2027-01-31")),
        ("2027-02-30", (True, None)),
        ("2027-1-31", (False, None)),
        ("31 January 2027", (False, None)),
        ("2027-01-31x", (False, None)),
    ],
)
def test_iso_calendar_date_keeps_the_day_as_written(text, expected):
    assert _iso_calendar_date(text) == expected


def test_stop_words():
    refused = types.SimpleNamespace(refused="HTTP 403", stopped=lambda: "request budget used up")
    spent = types.SimpleNamespace(refused="", stopped=lambda: "time budget used up")
    assert _budget_stop_text(refused) == "refused: HTTP 403"
    assert _budget_stop_text(spent) == "time budget used up"
    assert _stop_text("HTTP 202 (AWS WAF challenge)") == "refused: HTTP 202 (AWS WAF challenge)"
    assert _stop_text("robots.txt forbids this address") == "robots.txt forbids this address"
    assert _policy_stop("robots.txt forbids this address") == "robots.txt forbids this address"
    assert _policy_stop("timeout") == ""
    assert _policy_stop(None) == ""


@pytest.mark.parametrize(
    "text, plain", [("12", True), ("0", True), ("", False), ("1a", False), ("²", False),
                    ("١٢", False), (" 1", False)],
)
def test_plain_number_is_ascii_digits_only(text, plain):
    assert _plain_number(text) is plain


def test_more_jobs_remaining_reads_the_last_number_of_the_more_link():
    assert _more_jobs_remaining('<a class="more-link" href="?page=2">More Jobs 177</a>') == 177
    assert _more_jobs_remaining('<a class="more-link" href="?page=2">More Jobs</a>') is None
    assert _more_jobs_remaining('<a href="?page=2">More Jobs 9</a>') is None
    assert _has_more_link('<p><a class="more-link">More</a></p>') is True
    assert _has_more_link('<p><a class="next">More</a></p>') is False


LISTING = "https://relief.example/careers/vacancies"


@pytest.mark.parametrize(
    "href, page_url, expected",
    [
        ("?page=2", LISTING, f"{LISTING}?page=2"),
        ("/careers/vacancies/?page=3", f"{LISTING}?page=2", "https://relief.example/careers/vacancies/?page=3"),
        ("?page=2", f"{LISTING}?page=2", None),
        ("?page=1", f"{LISTING}?page=2", None),
        ("?page=two", LISTING, None),
        ("?page=2&subscribe=1", LISTING, None),
        ("https://other.example/careers/vacancies?page=2", LISTING, None),
        ("/careers/news?page=2", LISTING, None),
        ("javascript:next()", LISTING, None),
        ("?offset=20", LISTING, None),
    ],
)
def test_next_listing_page_stays_on_the_listing_and_moves_forward(href, page_url, expected):
    html = f'<a class="more-link" href="{href}">More Jobs 10</a>'
    assert _next_listing_page(html, page_url, LISTING) == expected


def test_next_listing_page_needs_a_more_link_with_an_address():
    assert _next_listing_page('<a class="more-link">More</a>', LISTING, LISTING) is None
    assert _next_listing_page('<a href="?page=2">Next</a>', LISTING, LISTING) is None


# --- extraction strategies -------------------------------------------------------------------

TABLE = """
<table>
  <tr><th>Position</th><th>Duty station</th><th>Closing</th></tr>
  <tr><td><a href="/careers/jobs/101">Programme Officer</a></td><td>Nairobi, Kenya</td>
      <td>31 January 2027</td></tr>
  <tr><td><a href="#top">Top</a> Senior Finance Manager (Regional)</td><td>Dakar, Senegal</td>
      <td>soon</td></tr>
</table>
"""


def test_tables_read_title_link_place_and_deadline_from_a_header_row(crawler):
    jobs = crawler._extract_from_tables(_soup(TABLE), BASE)
    assert jobs[0] == {"title": "Programme Officer",
                       "apply_url": "https://relief.example/careers/jobs/101",
                       "location_raw": "Nairobi, Kenya", "deadline": "2027-01-31"}
    # An anchor link is not an address; an unreadable deadline is left out.
    assert jobs[1]["location_raw"] == "Dakar, Senegal"
    assert "apply_url" not in jobs[1] and "deadline" not in jobs[1]
    assert len(jobs) == 2


def test_tables_without_a_header_or_with_one_row_give_nothing(crawler):
    no_header = "<table><tr><td>Alpha beta</td><td>Gamma</td></tr><tr><td>x</td></tr></table>"
    one_row = "<table><tr><th>Title</th><th>Location</th></tr></table>"
    assert crawler._extract_from_tables(_soup(no_header), BASE) == []
    assert crawler._extract_from_tables(_soup(one_row), BASE) == []


DIVS = """
<div class="job-card">
  <a href="/careers/jobs/201">Finance Officer</a>
  <p>Location: Dakar, Senegal</p>
  <p>Deadline: 2027-02-15</p>
</div>
<div class="job-card">
  <a href="javascript:void(0)">Logistics Coordinator</a>
  <p>Duty Station: Juba</p>
</div>
"""


def test_div_cards_read_a_link_title_and_labelled_place_and_deadline(crawler):
    jobs = crawler._extract_from_divs_lists(_soup(DIVS), BASE)
    assert jobs == [
        {"title": "Finance Officer", "apply_url": "https://relief.example/careers/jobs/201",
         "location_raw": "Dakar, Senegal", "deadline": "2027-02-15"},
        {"title": "Logistics Coordinator", "location_raw": "Juba"},
    ]


LINKS = """
<ul>
  <li><a href="/careers/jobs/301">Monitoring and Evaluation Officer</a> Location: Kampala, Uganda
  </li>
  <li><a href="/about">About us</a></li>
  <li><a href="#top">Back to the top of this page</a></li>
  <li><a href="/stories/2026/field-report">A long story from the field this year</a></li>
  <li><a href="/x">Tiny</a></li>
</ul>
"""


def test_links_without_heuristics_keep_job_words_and_long_titles(crawler):
    jobs = crawler._extract_from_links(_soup(LINKS), BASE)
    assert jobs == [
        {"title": "Monitoring and Evaluation Officer",
         "apply_url": "https://relief.example/careers/jobs/301",
         "location_raw": "Kampala, Uganda"},
        {"title": "A long story from the field this year",
         "apply_url": "https://relief.example/stories/2026/field-report"},
    ]


@pytest.mark.xfail(strict=True, reason=(
    "Reported by T-1: 'Closing[:\\s]+' captures 'date: 2027-01-31' from 'Closing date: "
    "2027-01-31', and _parse_deadline reads that as 2031-01-27. Not fixed here (tests only)."
))
def test_a_closing_date_label_gives_the_written_day(crawler):
    html = ('<ul><li><a href="/careers/jobs/401">Programme Manager, Education</a> '
            'Closing date: 2027-01-31</li></ul>')
    [job] = crawler._extract_from_links(_soup(html), BASE)
    assert job.get("deadline") == "2027-01-31"


def _ld(payload):
    return f'<script type="application/ld+json">{json.dumps(payload)}</script>'


def test_structured_data_reads_postings_in_every_json_ld_shape_and_microdata(crawler):
    posting = {"@type": "JobPosting", "title": "Health Adviser", "url": "/careers/jobs/501"}
    html = "".join([
        _ld(posting),
        _ld({"@graph": [dict(posting, title="WASH Engineer", url="/careers/jobs/502"),
                        {"@type": "Organization", "name": "Example Relief"}]}),
        _ld({"itemListElement": [{"item": dict(posting, title="Grants Manager",
                                                url="/careers/jobs/503")}, {"item": "x"}]}),
        _ld([dict(posting, title="Shelter Specialist", url="/careers/jobs/504")]),
        _ld({"@type": ["JobPosting"], "title": "Data Analyst", "url": "/careers/jobs/505"}),
        '<script type="application/ld+json">{not json</script>',
        '<div itemscope itemtype="https://schema.org/JobPosting">'
        '<span itemprop="title">Protection Officer</span>'
        '<a itemprop="url" href="/careers/jobs/506">Apply</a>'
        '<span itemprop="jobLocation">Amman, Jordan</span>'
        '<span itemprop="validThrough">2027-03-01</span></div>',
        '<div itemscope itemtype="https://schema.org/JobPosting">'
        '<span itemprop="title">No Link Officer</span></div>',
    ])
    jobs = crawler._extract_from_structured_data(_soup(html), BASE)
    assert [job["title"] for job in jobs] == [
        "Health Adviser", "WASH Engineer", "Grants Manager", "Shelter Specialist",
        "Data Analyst", "Protection Officer"]
    assert all(job["apply_url"].startswith("https://relief.example/careers/jobs/50")
               for job in jobs)
    assert jobs[-1] == {"title": "Protection Officer",
                        "apply_url": "https://relief.example/careers/jobs/506",
                        "location_raw": "Amman, Jordan", "deadline": "2027-03-01"}
    assert all(job["record_class"] == "job_posting" for job in jobs[:-1])


@pytest.mark.parametrize(
    "data, expected",
    [
        ({"title": "A Role", "applicationUrl": "/a"}, {"apply_url": "https://relief.example/a"}),
        ({"title": "A Role", "url": "", "jobUrl": "/j"},
         {"apply_url": "https://relief.example/j"}),
        ({"title": "A Role", "url": "/a", "jobLocation": {"address": {
            "addressLocality": "Geneva", "addressRegion": "GE", "addressCountry": "CH"}}},
         {"location_raw": "Geneva, GE, CH", "structured_region": "GE"}),
        ({"title": "A Role", "url": "/a",
          "jobLocation": {"address": {"streetAddress": "1 Rue Example"}}},
         {"location_raw": "1 Rue Example"}),
        ({"title": "A Role", "url": "/a", "jobLocation": {"address": "Nairobi"}},
         {"location_raw": "Nairobi"}),
        ({"title": "A Role", "url": "/a", "jobLocation": {"name": "Head office"}},
         {"location_raw": "Head office"}),
        ({"title": "A Role", "url": "/a", "closingDate": "2027-04-30"},
         {"deadline": "2027-04-30"}),
        ({"title": "A Role", "url": "/a", "validThrough": "whenever",
          "applicationDeadline": "2027-05-01"}, {"deadline": "2027-05-01"}),
        ({"title": "A Role", "url": "/a", "baseSalary": {"minValue": 10, "maxValue": 20}},
         {"salary_raw": "10 - 20"}),
        ({"title": "A Role", "url": "/a", "baseSalary": {"value": "50000"}},
         {"salary_raw": "50000"}),
        ({"title": "A Role", "url": "/a", "hiringOrganization": {"name": " Example Relief "}},
         {"employer": "Example Relief"}),
        ({"title": "A Role", "url": "/a", "employmentType": "FULL_TIME"},
         {"employment_type": "FULL_TIME"}),
    ],
)
def test_parse_job_posting_fields(crawler, data, expected):
    job = crawler._parse_job_posting(data, BASE)
    assert job["title"] == "A Role"
    assert job["record_class"] == "job_posting"
    for name, value in expected.items():
        assert job[name] == value


@pytest.mark.parametrize("data", [{"title": "A Role"}, {"url": "/a"}, {"title": "", "url": "/a"}])
def test_parse_job_posting_needs_a_title_and_a_link(crawler, data):
    assert crawler._parse_job_posting(data, BASE) is None


GENERIC = """
<body>
  <nav><a href="/careers/jobs/nav">Navigation vacancy link here</a></nav>
  <div>
    <a href="/careers/jobs/601">Nutrition Programme Lead</a> Location: Goma
    <a href="https://www.facebook.com/examplerelief">Follow us on Facebook today</a>
    <a href="/careers/jobs/602">Jobs in Goma</a>
    <a href="/careers/jobs/603">Jobs 24</a>
    <a href="/privacy">Privacy</a>
  </div>
  <footer><a href="/careers/jobs/foot">Footer vacancy link here</a></footer>
</body>
"""


def test_generic_fallback_reads_body_links_outside_navigation(crawler):
    jobs = crawler._extract_generic_fallback(_soup(GENERIC), BASE)
    # Links read their place from the whole parent, so links sharing a parent share it.
    assert jobs == [
        {"title": "Nutrition Programme Lead", "apply_url": "https://relief.example/careers/jobs/601",
         "location_raw": "Goma"},
        {"title": "Jobs in Goma", "apply_url": "https://relief.example/careers/jobs/602",
         "location_raw": "Goma"},
    ]


def test_generic_fallback_prefers_the_main_element(crawler):
    html = ('<body><div><a href="/outside">Outside the main content</a></div>'
            '<main><a href="/careers/jobs/701">Inside the main content</a></main></body>')
    jobs = crawler._extract_generic_fallback(_soup(html), BASE)
    assert [job["apply_url"] for job in jobs] == ["https://relief.example/careers/jobs/701"]


def _core(crawler, html):
    def run():
        LISTING_STRATEGY.set(None)
        jobs = crawler._extract_jobs_from_html_core(html, BASE)
        return jobs, LISTING_STRATEGY.get()

    return contextvars.copy_context().run(run)


@pytest.mark.parametrize(
    "html, strategy, count",
    [
        (_ld({"@type": "JobPosting", "title": "Health Adviser", "url": "/j/1"}) + TABLE,
         "structured-first", 1),
        (TABLE, "sequential-tables", 2),
        (DIVS, "sequential-divs", 2),
        ("<html><body><p>No vacancies today.</p></body></html>", "none", 0),
    ],
)
def test_without_a_selector_the_strategies_run_in_order(crawler, html, strategy, count):
    jobs, used = _core(crawler, html)
    assert used == strategy
    assert len(jobs) == count


def test_a_failing_selector_falls_back_to_the_ordered_strategies(crawler):
    def broken(html, base_url, strategies):
        raise RuntimeError("selector broke")

    crawler.strategy_selector = types.SimpleNamespace(select_and_validate=broken)
    assert _core(crawler, TABLE)[1] == "sequential-tables"


def test_the_selector_names_the_strategy_it_used(crawler):
    seen = {}

    def select(html, base_url, strategies):
        seen["names"] = sorted(strategies)
        return strategies["tables"](html, base_url), {"strategy_used": "tables"}

    crawler.strategy_selector = types.SimpleNamespace(select_and_validate=select)
    jobs, used = _core(crawler, TABLE)
    assert used == "selector-tables"
    assert len(jobs) == 2
    assert seen["names"] == ["divs", "generic", "links", "structured", "tables"]


def test_json_ld_wins_before_the_selector_is_asked(crawler):
    crawler.strategy_selector = types.SimpleNamespace(
        select_and_validate=lambda *args: pytest.fail("selector asked"))
    html = _ld({"@type": "JobPosting", "title": "Health Adviser", "url": "/j/1"})
    assert _core(crawler, html)[1] == "structured-first"


# --- read-only database helpers, with fake connections ---------------------------------------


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


def test_saved_jobs_for_pages_reads_jobs_by_link_and_the_runs_turn_and_day(crawler):
    # C-1: the database answers "is the description blank", never the description itself.
    conn = _Conn(
        [(11, "https://relief.example/careers/jobs/1", date(2027, 1, 31), None, False),
         (12, "https://relief.example/careers/jobs/1", None, datetime(2026, 12, 1), True),
         (13, "https://relief.example/careers/jobs/2", "2027-02-01", None, True)],
        (6, date(2026, 12, 26)),
    )
    crawler._get_db_conn = lambda: conn
    saved, run_number, run_day = crawler._saved_jobs_for_pages(42, "run-token")
    assert saved == {
        link_key("https://relief.example/careers/jobs/1"): [
            saved_job(11, date(2027, 1, 31), hidden=False, description_blank=False),
            saved_job(12, None, hidden=True, description_blank=True)],
        link_key("https://relief.example/careers/jobs/2"): [
            saved_job(13, "2027-02-01", hidden=False, description_blank=True)],
    }
    assert (run_number, run_day) == (6, date(2026, 12, 26))
    timeout, jobs_sql, count_sql = conn.statements
    assert timeout == ("SET LOCAL statement_timeout = '30s'", None)
    assert jobs_sql == (
        "SELECT id, apply_url, deadline, deleted_at, "
        "(description IS NULL OR btrim(description, %s) = '') AS description_blank "
        "FROM jobs WHERE source_id = %s",
        (STRIP_WHITESPACE, "42"),
    )
    assert "description," not in jobs_sql[0].replace("btrim(description,", "")
    assert count_sql[1] == ("run-token", "42", BLANK_DESC_ENRICH_RUN_KIND)
    assert "run_kind IS NULL OR run_kind <> %s" in count_sql[0]
    assert (conn.rolled_back, conn.closed) == (1, 1)


@pytest.mark.parametrize("blank", [True, False, None])
def test_saved_jobs_for_pages_passes_the_databases_blank_answer_through(crawler, blank):
    conn = _Conn([(21, "https://relief.example/careers/jobs/9", None, None, blank)], (0, None))
    crawler._get_db_conn = lambda: conn
    saved, _, _ = crawler._saved_jobs_for_pages("s", "t")
    [job] = saved[link_key("https://relief.example/careers/jobs/9")]
    assert job.description_blank is bool(blank)


def test_saved_jobs_for_pages_counts_no_crawl_as_turn_zero(crawler):
    conn = _Conn([], (None, None))
    crawler._get_db_conn = lambda: conn
    assert crawler._saved_jobs_for_pages("s", "t") == ({}, 0, None)


def test_saved_jobs_for_pages_closes_on_error_and_raises(crawler):
    conn = _Conn(fail=True)
    crawler._get_db_conn = lambda: conn
    with pytest.raises(RuntimeError):
        crawler._saved_jobs_for_pages("s", "t")
    assert conn.closed == 1


@pytest.mark.parametrize("rows, expected", [([("abc123",)], "abc123"), ([(None,)], None),
                                            ([], None)])
def test_previous_listing_ids_hash_reads_the_latest_complete_crawl(crawler, rows, expected):
    conn = _Conn(rows)
    crawler._get_db_conn = lambda: conn
    assert crawler._previous_listing_ids_hash(7) == expected
    [_, (sql, params)] = conn.statements
    assert params == ("7",)
    assert "listing_complete IS TRUE" in sql and "ORDER BY ran_at DESC LIMIT 1" in sql
    assert (conn.rolled_back, conn.closed) == (1, 1)


def test_previous_listing_ids_hash_is_none_when_the_database_is_away(crawler):
    def refuse():
        raise OSError("no route")

    crawler._get_db_conn = refuse
    assert crawler._previous_listing_ids_hash("s") is None
    failing = _Conn(fail=True)
    crawler._get_db_conn = lambda: failing
    assert crawler._previous_listing_ids_hash("s") is None
    assert failing.closed == 1


@pytest.mark.parametrize("method, answer", [("_previous_kept_row", (5, 3)),
                                            ("_previous_reader_name", ("pageup",))])
def test_previous_log_reads(monkeypatch, method, answer):
    calls = []
    conn = _Conn(answer)

    def connect(url, connect_timeout):
        calls.append((url, connect_timeout))
        return conn

    monkeypatch.setattr(simple_crawler.psycopg2, "connect", connect)
    assert getattr(SimpleCrawler(""), method)("s") is None
    assert calls == []

    crawler = SimpleCrawler("postgresql://reader@127.0.0.1/db")
    expected = answer if method == "_previous_kept_row" else answer[0]
    assert getattr(crawler, method)("s") == expected
    assert calls == [("postgresql://reader@127.0.0.1/db", 2)]
    assert conn.closed == 1

    conn = _Conn(None)
    assert getattr(crawler, method)("s") is None

    conn = _Conn(fail=True)
    assert getattr(crawler, method)("s") is None
    assert conn.closed == 1

    def refuse(url, connect_timeout):
        raise OSError("no route")

    monkeypatch.setattr(simple_crawler.psycopg2, "connect", refuse)
    assert getattr(crawler, method)("s") is None


def test_validate_sql_construction(crawler):
    check = crawler._validate_sql_construction
    check(["a", "b", "c"], [1, "NOW()", 3], ["%s", "NOW()", "%s"], [1, 3])
    with pytest.raises(ValueError, match="INSERT has duplicate fields"):
        check(["a", "a"], [1, 2], ["%s", "%s"], [1, 2])
    with pytest.raises(ValueError, match="UPDATE field/placeholder mismatch"):
        check(["a", "b"], [1, 2], ["%s"], [1, 2], operation="UPDATE")
    with pytest.raises(ValueError, match="placeholder/value mismatch"):
        check(["a", "b"], [1, "NOW()"], ["%s", "NOW()"], [1, 2])
    with pytest.raises(ValueError, match="NOW\\(\\) value at index 0"):
        check(["a", "b"], ["NOW()", 2], ["%s", "NOW()"], [2])
