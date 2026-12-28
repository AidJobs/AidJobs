"""C-5: a crawl logs only the rejects not seen before, in one insert, and stores its listing page
again only when the listing changed.

No network and no database: the crawl's seams are fakes, and every write goes to a fake
connection that records each statement. What the reject insert does in PostgreSQL (a repeat
reject writes no row) is proved against a real database in test_crawl_ownership.py.
"""
from __future__ import annotations

import asyncio
import json
import os
import types
from datetime import datetime

import pytest

import core.html_storage as html_storage_module
import core.rollout_config as rollout_config
import crawler_v2.job_pages as job_pages
from contracts.admission import log_admission_rejections
from contracts.outbound import crawl_budget
from core.extraction_logger import REJECTS_SQL, ExtractionLogger, log_new_rejects, reject_rows
from core.html_storage import HTMLStorage
from crawler_v2.listing_completeness import complete_catalogue
from crawler_v2.listing_fingerprint import listing_ids_fingerprint
from crawler_v2.simple_crawler import LISTING_READER, LISTING_STRATEGY, SimpleCrawler

CAREERS = "https://relief.example/careers/vacancies"
SOURCE_ID = "6f1c2a52-6d0c-4d3e-9d8f-0c6e8b7f1a01"
SOURCE = {"id": SOURCE_ID, "org_name": "Example Relief", "careers_url": CAREERS,
          "source_type": "html"}
LISTING_HTML = "<html><body><ul><li>listing</li></ul></body></html>"
RAW_PAGE_ID = "8d4b1c1e-0000-4000-8000-000000000001"


# --- a database that records statements ------------------------------------------------------


class _Cursor:
    def __init__(self, database):
        self.database = database
        self.rowcount = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        fail = self.database.fail_on
        if fail and fail in sql:
            raise RuntimeError("the write failed")
        self.database.statements.append((sql, params))
        if "INSERT INTO failed_inserts" in sql and isinstance(params, dict):
            self.rowcount = len(params["urls"])

    def fetchone(self):
        return (RAW_PAGE_ID,)


class _Connection:
    def __init__(self, database):
        self.database = database

    def cursor(self):
        return _Cursor(self.database)

    def commit(self):
        self.database.commits += 1

    def rollback(self):
        self.database.rollbacks += 1

    def close(self):
        self.database.closed += 1


class _Database:
    def __init__(self, fail_on=None, refuse=False):
        self.fail_on = fail_on
        self.refuse = refuse
        self.statements = []
        self.connections = self.commits = self.rollbacks = self.closed = 0

    def connect(self):
        if self.refuse:
            raise RuntimeError("connection refused")
        self.connections += 1
        return _Connection(self)

    def written(self, table):
        return [params for sql, params in self.statements if f"INSERT INTO {table}" in sql]


def _logger(database):
    logger = ExtractionLogger("postgresql://unused@127.0.0.1/none")
    logger._get_db_conn = database.connect
    return logger


# --- a crawl with fake seams -----------------------------------------------------------------


class _Run:
    token = "run-c5"

    async def save(self, save_jobs, jobs, source_id, org_name, **kwargs):
        return {"inserted": len(jobs), "updated": 0, "skipped": 0, "failed": 0}


def _vacancy(n, **fields):
    return {"title": f"Programme Officer {n}",
            "apply_url": f"{CAREERS}/{2000 + n}-programme-officer", **fields}


ABOUT = {"title": "About us", "apply_url": "https://relief.example/about"}


class _OneDay(datetime):
    """Copies go under a dated folder; every crawl here is on the same day."""

    @classmethod
    def utcnow(cls):
        return datetime(2026, 12, 27, 12, 0, 0)


@pytest.fixture(autouse=True)
def one_day(monkeypatch):
    monkeypatch.setattr(html_storage_module, "datetime", _OneDay)


@pytest.fixture
def crawler(monkeypatch, tmp_path):
    monkeypatch.setattr(
        rollout_config, "_rollout_config",
        types.SimpleNamespace(should_use_new_extractor=lambda url: False, rollout_percent=0),
    )
    crawler = SimpleCrawler("postgresql://unused@127.0.0.1/none")
    crawler.database = _Database()
    crawler._get_db_conn = crawler.database.connect
    crawler.extraction_logger = _logger(crawler.database)
    crawler.html_storage = HTMLStorage(storage_path=str(tmp_path / "raw-html"))
    crawler.quality_scorer = None
    crawler.page = (200, LISTING_HTML, "")
    crawler.rows = []

    async def fetch_page(url):
        return crawler.page

    async def listing_jobs(html, careers_url):
        LISTING_READER.set("pageup")
        LISTING_STRATEGY.set(None)
        rows = [dict(row) for row in crawler.rows]
        return rows, complete_catalogue(len(rows), pages=1, stop="no More Jobs link")

    async def detail(job, base_url):
        return dict(job, description="<p>Read.</p>", location_raw="Nairobi, Kenya",
                    page_read=True)

    crawler._fetch_page = fetch_page
    crawler._listing_jobs = listing_jobs
    crawler._saved_jobs_for_pages = lambda source_id, token: ({}, 0, None)
    crawler._previous_listing_ids_hash = lambda source_id: None
    crawler._previous_kept_row = lambda source_id: None
    crawler._previous_reader_name = lambda source_id: None
    crawler.enrich_job_from_detail_page = detail
    return crawler


def _crawl(crawler):
    async def go():
        with crawl_budget():
            return await crawler.crawl_source(dict(SOURCE), _Run())

    return asyncio.run(go())


def _raw_page_ids(crawler):
    """The raw_page_id of each crawl's extraction log row, in order."""
    return [params[1] for params in crawler.database.written("extraction_logs")]


# --- rejects ---------------------------------------------------------------------------------


def test_a_crawls_rejects_are_one_insert_held_back_rows_first(crawler, monkeypatch):
    monkeypatch.setattr(job_pages, "NEW_PAGE_CAP", 1)
    crawler.rows = [_vacancy(1), _vacancy(2), ABOUT]
    result = _crawl(crawler)
    assert result["status"] == "ok"
    inserts = [sql for sql, _ in crawler.database.statements if "failed_inserts" in sql]
    assert inserts == [REJECTS_SQL], "one statement for every reject of the crawl"
    [params] = crawler.database.written("failed_inserts")
    assert params["source_id"] == SOURCE_ID
    assert params["reasons"][0] == "detail_unconfirmed"
    assert params["urls"][0] in (_vacancy(1)["apply_url"], _vacancy(2)["apply_url"])
    assert params["urls"][1:] == [ABOUT["apply_url"]]
    assert len(params["reasons"]) == len(params["payloads"]) == 2


def test_a_second_identical_crawl_sends_the_same_single_insert(crawler, monkeypatch):
    monkeypatch.setattr(job_pages, "NEW_PAGE_CAP", 1)
    crawler.rows = [_vacancy(1), _vacancy(2), ABOUT]
    _crawl(crawler)
    _crawl(crawler)
    first, second = crawler.database.written("failed_inserts")
    assert first == second, "the database, not the crawl, drops what is already recorded"


def test_a_crawl_without_rejects_opens_no_connection_for_them(crawler):
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    _crawl(crawler)
    assert crawler.database.written("failed_inserts") == []


def test_n_rejects_are_one_statement_on_one_connection():
    database = _Database()
    rejected = [(_vacancy(n), "thin_vacancy") for n in range(1, 26)]
    assert _logger(database).log_rejects(rejected, SOURCE_ID) == 25
    assert [sql for sql, _ in database.statements] == [REJECTS_SQL]
    assert (database.connections, database.commits, database.closed) == (1, 1, 1)
    [params] = database.written("failed_inserts")
    assert params["urls"] == [job["apply_url"] for job, _ in rejected]


def test_each_row_is_what_the_per_row_log_wrote():
    jobs = [
        (dict(_vacancy(1), admitted=False, description="x" * 900), "thin_vacancy"),
        (dict(ABOUT, record_class="html"), "no_qualifying_family"),
    ]

    class PerRow:
        rows = []

        def log_failed_insert(self, **kwargs):
            assert kwargs["operation"] == "reject"
            self.rows.append((kwargs["source_url"], kwargs["error"], json.dumps(kwargs["payload"])))

    per_row = PerRow()
    log_admission_rejections(per_row, jobs, SOURCE_ID)
    assert reject_rows(jobs) == per_row.rows
    payload = json.loads(reject_rows(jobs)[0][2])
    assert "admitted" not in payload and len(payload["description"]) == 200


def test_a_repeat_in_one_crawl_is_sent_once_but_rows_without_a_link_always():
    blank = {"title": "No link"}
    rejected = [
        (_vacancy(1), "thin_vacancy"),
        (_vacancy(1), "thin_vacancy"),
        (_vacancy(1), "detail_unconfirmed"),
        (blank, "no_qualifying_family"),
        (blank, "no_qualifying_family"),
    ]
    rows = reject_rows(rejected)
    assert [(url, reason) for url, reason, _ in rows] == [
        (_vacancy(1)["apply_url"], "thin_vacancy"),
        (_vacancy(1)["apply_url"], "detail_unconfirmed"),
        ("", "no_qualifying_family"),
        ("", "no_qualifying_family"),
    ]


def test_a_value_postgresql_refuses_is_cleaned_so_one_row_cannot_lose_the_batch():
    odd = {"title": "Officer\x00 \ud800", "apply_url": "https://relief.example/jobs/1\x00"}
    [(url, reason, payload)] = reject_rows([(odd, "thin\x00_vacancy")])
    assert url == "https://relief.example/jobs/1" and reason == "thin_vacancy"
    assert json.loads(payload)["title"] == "Officer ?"
    assert "\\u0000" not in payload and "\\ud800" not in payload
    plain = [(_vacancy(1), "thin_vacancy")]
    assert reject_rows(plain)[0][2] == json.dumps({k: str(v) for k, v in _vacancy(1).items()})


def test_no_rejects_open_no_connection():
    database = _Database()
    assert _logger(database).log_rejects([], SOURCE_ID) == 0
    log_new_rejects(_logger(database), [], SOURCE_ID)
    log_new_rejects(None, [(_vacancy(1), "thin_vacancy")], SOURCE_ID)
    assert database.connections == 0


@pytest.mark.parametrize("database", [_Database(fail_on="failed_inserts"),
                                      _Database(refuse=True)])
def test_a_failed_reject_write_returns_none_and_never_raises(database):
    assert _logger(database).log_rejects([(_vacancy(1), "thin_vacancy")], SOURCE_ID) is None
    assert database.closed == database.connections
    assert database.rollbacks == (1 if database.connections else 0)


def test_a_logger_that_raises_or_lacks_the_batch_never_fails_the_caller():
    class Raises:
        def log_rejects(self, rejected, source_id):
            raise RuntimeError("broken")

    log_new_rejects(Raises(), [(_vacancy(1), "thin_vacancy")], SOURCE_ID)
    log_new_rejects(object(), [(_vacancy(1), "thin_vacancy")], SOURCE_ID)


@pytest.mark.parametrize("database", [_Database(fail_on="failed_inserts"),
                                      _Database(refuse=True)])
def test_a_failed_reject_write_does_not_fail_the_crawl(crawler, monkeypatch, database):
    monkeypatch.setattr(job_pages, "NEW_PAGE_CAP", 1)
    crawler.rows = [_vacancy(1), _vacancy(2), ABOUT]
    crawler.extraction_logger = _logger(database)
    result = _crawl(crawler)
    assert result["status"] == "ok"
    assert result["counts"]["inserted"] == 1, "the crawl went on to save its admitted job"


# --- raw HTML --------------------------------------------------------------------------------


def _stored_files(crawler):
    base = crawler.html_storage.base_path
    return sorted(p for p in base.rglob("*.html"))


def test_the_first_crawl_stores_the_page_and_its_row(crawler):
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    _crawl(crawler)
    [row] = crawler.database.written("raw_pages")
    assert row[0] == CAREERS and row[1] == 200 and row[4] == SOURCE_ID
    [stored] = _stored_files(crawler)
    assert stored.read_text(encoding="utf-8") == LISTING_HTML
    assert _raw_page_ids(crawler) == [RAW_PAGE_ID]


def test_an_unchanged_listing_is_not_stored_again(crawler):
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    _crawl(crawler)
    # The page itself differs (a token, a timestamp); the listing it holds does not.
    crawler.page = (200, LISTING_HTML.replace("listing", "listing 2"), "")
    _crawl(crawler)
    assert len(crawler.database.written("raw_pages")) == 1
    [stored] = _stored_files(crawler)
    assert stored.read_text(encoding="utf-8") == LISTING_HTML
    assert _raw_page_ids(crawler) == [RAW_PAGE_ID, None]


def test_a_changed_listing_is_stored_again(crawler):
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    _crawl(crawler)
    crawler.rows.append(_vacancy(2, location_raw="Nairobi, Kenya"))
    crawler.page = (200, LISTING_HTML + "<!-- two -->", "")
    _crawl(crawler)
    _crawl(crawler)
    assert len(crawler.database.written("raw_pages")) == 2
    [stored] = _stored_files(crawler)  # one file a day, as before
    assert stored.read_text(encoding="utf-8").endswith("<!-- two -->")
    assert _raw_page_ids(crawler) == [RAW_PAGE_ID, RAW_PAGE_ID, None]


def test_a_listing_without_links_is_stored_every_time(crawler):
    crawler.rows = []
    _crawl(crawler)
    _crawl(crawler)
    assert len(crawler.database.written("raw_pages")) == 2


def test_a_refused_page_is_stored_every_time(crawler):
    crawler.page = (403, "<html>denied</html>", "HTTP 403")
    for _ in range(2):
        assert _crawl(crawler)["message"] == "Refused: HTTP 403"
    assert len(crawler.database.written("raw_pages")) == 2
    assert _raw_page_ids(crawler) == [RAW_PAGE_ID, RAW_PAGE_ID]


def test_a_page_stored_over_the_last_listing_copy_ends_the_skip(crawler):
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    _crawl(crawler)
    crawler.page = (403, "<html>denied</html>", "HTTP 403")
    _crawl(crawler)  # the same day's file now holds the refusal
    crawler.page = (200, LISTING_HTML, "")
    _crawl(crawler)
    assert len(crawler.database.written("raw_pages")) == 3
    [stored] = _stored_files(crawler)
    assert stored.read_text(encoding="utf-8") == LISTING_HTML


def test_a_deleted_copy_is_stored_again(crawler):
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    _crawl(crawler)
    [stored] = _stored_files(crawler)
    stored.unlink()
    _crawl(crawler)
    assert len(crawler.database.written("raw_pages")) == 2
    assert len(_stored_files(crawler)) == 1


def test_a_listing_reader_error_still_stores_the_page(crawler):
    async def broken(html, careers_url):
        raise RuntimeError("reader broke")

    crawler._listing_jobs = broken
    result = _crawl(crawler)
    assert (result["status"], result["message"]) == ("failed", "reader broke")
    assert len(crawler.database.written("raw_pages")) == 1
    assert len(_stored_files(crawler)) == 1


@pytest.mark.parametrize("broken", ["store", "listing_unchanged"])
def test_a_storage_failure_does_not_fail_the_crawl(crawler, broken):
    def boom(*args, **kwargs):
        raise OSError("disk full")

    setattr(crawler.html_storage, broken, boom)
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    for _ in range(2):
        result = _crawl(crawler)
        assert result["status"] == "ok"
    assert crawler.database.written("raw_pages") == []
    assert _raw_page_ids(crawler) == [None, None]


def test_a_note_that_cannot_be_written_stores_the_listing_every_crawl(crawler, monkeypatch):
    def refuse(*args):
        raise PermissionError("read-only folder")

    monkeypatch.setattr(html_storage_module.os, "replace", refuse)
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    for _ in range(2):
        assert _crawl(crawler)["status"] == "ok"
    assert len(crawler.database.written("raw_pages")) == 2
    assert _raw_page_ids(crawler) == [RAW_PAGE_ID, RAW_PAGE_ID]


def test_a_copy_whose_row_failed_is_stored_again(crawler):
    crawler.database.fail_on = "raw_pages"
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    assert _crawl(crawler)["status"] == "ok"
    assert _raw_page_ids(crawler) == [None]
    crawler.database.fail_on = None
    _crawl(crawler)
    assert len(crawler.database.written("raw_pages")) == 1, "not noted until its row was saved"
    assert _raw_page_ids(crawler) == [None, RAW_PAGE_ID]


def test_a_raising_page_store_fails_the_crawl_once_and_is_not_repeated(crawler):
    calls = []

    def record_raw_page(*args):
        calls.append(args)
        raise RuntimeError("connection already closed")

    crawler._record_raw_page = record_raw_page
    crawler.rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    result = _crawl(crawler)
    assert result["status"] == "failed", "as when the page was stored before the read"
    assert len(calls) == 1


def test_a_raising_fallback_store_still_returns_the_failed_crawl(crawler):
    calls = []

    async def broken(html, careers_url):
        raise RuntimeError("reader broke")

    def record_raw_page(*args):
        calls.append(args)
        raise RuntimeError("connection already closed")

    crawler._listing_jobs = broken
    crawler._record_raw_page = record_raw_page
    assert _crawl(crawler) == {"status": "failed", "message": "reader broke",
                               "counts": {"found": 0, "inserted": 0, "updated": 0,
                                          "skipped": 0}}
    assert calls == [(CAREERS, 200, LISTING_HTML, SOURCE_ID)]


# --- the stored listing note -----------------------------------------------------------------


@pytest.fixture
def storage(tmp_path):
    return HTMLStorage(storage_path=str(tmp_path))


def _store(storage, html, listing="hash-1", source_id="s1"):
    path = storage.store(CAREERS, html, source_id)
    storage.remember_listing(CAREERS, source_id, listing, path)
    return path


def test_a_noted_copy_matches_only_its_own_listing(storage):
    _store(storage, LISTING_HTML)
    assert storage.listing_unchanged(CAREERS, "s1", "hash-1") is True
    assert storage.listing_unchanged(CAREERS, "s1", "hash-2") is False
    assert storage.listing_unchanged(CAREERS, "s1", None) is False
    assert storage.listing_unchanged(CAREERS, "s2", "hash-1") is False
    assert storage.listing_unchanged(CAREERS + "/other", "s1", "hash-1") is False


def test_without_a_source_the_note_is_kept_per_page(storage):
    _store(storage, LISTING_HTML, source_id=None)
    assert storage.listing_unchanged(CAREERS, None, "hash-1") is True


def test_a_copy_written_over_without_a_note_is_not_matched(storage):
    _store(storage, LISTING_HTML)
    storage.store(CAREERS, LISTING_HTML + "<!-- later -->", "s1")
    assert storage.listing_unchanged(CAREERS, "s1", "hash-1") is False


def test_a_missing_or_unreadable_note_is_not_matched(storage):
    path = _store(storage, LISTING_HTML)
    note = storage._listing_record(CAREERS, "s1")
    note.write_text("{not json", encoding="utf-8")
    assert storage.listing_unchanged(CAREERS, "s1", "hash-1") is False
    note.unlink()
    assert storage.listing_unchanged(CAREERS, "s1", "hash-1") is False
    _store(storage, LISTING_HTML)
    os.remove(storage.base_path / path)
    assert storage.listing_unchanged(CAREERS, "s1", "hash-1") is False


def test_noting_a_missing_copy_does_not_raise(storage):
    storage.remember_listing(CAREERS, "s1", "hash-1", "no/such/file.html")
    assert storage.listing_unchanged(CAREERS, "s1", "hash-1") is False


def test_the_crawl_notes_the_listing_fingerprint(crawler):
    rows = [_vacancy(1, location_raw="Nairobi, Kenya")]
    crawler.rows = rows
    _crawl(crawler)
    fingerprint, _ = listing_ids_fingerprint(rows)
    assert crawler.html_storage.listing_unchanged(CAREERS, SOURCE_ID, fingerprint) is True
