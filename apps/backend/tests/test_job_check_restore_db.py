"""Crawl restore and observation under the per-job confirmation rule against real PostgreSQL
(contract §6 and §8 Case C; plan 8.8 and 8.16).

Runs where tests/test_crawl_ownership.py runs, with the same guards, imported from it. In CI
the crawler and the finish connect as aidjobs_app.
"""
import asyncio
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

from contracts import job_check_mode, persist
from contracts.identity import algorithm_a, algorithm_b
from contracts.reader import Request, Response
from crawler_v2 import job_pages
from crawler_v2.api_crawler import SimpleAPICrawler
from crawler_v2.rss_crawler import SimpleRSSCrawler
from crawler_v2.simple_crawler import SimpleCrawler
from tests import test_oracle as oracle_tests

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    ADMIN_URL,
    COMPLETE,
    PARTIAL,
    TEST_URL,
    _add_source,
    _counting_rows,
    _crawler,
    _expiry_record,
    _html_crawl,
    _job,
    _lifecycle,
    _listing_crawl,
    _migrate_runner,
    _observing_crawl,
    _orch,
    _seen_long_ago,
    _sql,
    _thin,
    db,
    schema,
)

MIGRATIONS = Path(__file__).resolve().parents[3] / "infra" / "migrations"
REASON = job_check_mode.HIDDEN_REASON
PAST, FUTURE = "2000-01-01", "2999-12-31"
VISIBLE = ("active", False, None, None)
HIDDEN = ("active", True, "system", REASON)
OTHER_SUPPRESSION = [
    pytest.param("admin", "Duplicate", id="admin"),
    pytest.param("admin", REASON, id="admin-with-the-rules-reason"),
    pytest.param("system", "Source deleted", id="source-deleted"),
    pytest.param("system", "Organization cleanup: Example", id="other-system-reason"),
    pytest.param(None, None, id="no-reason"),
]


def _migration():
    held = MIGRATIONS / "held" / "pjc_job_check.sql"
    return held if held.exists() else MIGRATIONS / "pjc_job_check.sql"


@pytest.fixture(scope="module")
def migrated(schema):  # noqa: F811
    _migrate_runner()._run_psql_file(ADMIN_URL, _migration())


@pytest.fixture(autouse=True)
def _clean(migrated, db):  # noqa: F811
    yield


def _mode(monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)


@pytest.fixture
def live(monkeypatch):
    _mode(monkeypatch, job_check_mode.LIVE)


@pytest.fixture(params=[job_check_mode.LIVE, job_check_mode.HOLD])
def on(request, monkeypatch):
    _mode(monkeypatch, request.param)


@pytest.fixture(params=[job_check_mode.OFF, job_check_mode.REPORT])
def off(request, monkeypatch):
    _mode(monkeypatch, request.param)


def _store(source, n=1, *, title=None, url=None, status="active", deadline=None, hidden=True,
           by="system", reason=REASON, key=None, description="Stored description"):
    title = title or f"Programme Officer {n}"
    url = url or f"https://example.org/jobs/{n}"
    return _sql(
        """
        INSERT INTO jobs (source_id, org_name, title, apply_url, canonical_hash, status,
                          expired_at, deadline, description, deleted_at, deleted_by,
                          deletion_reason, created_at, last_seen_at)
        VALUES (%s, 'Example', %s, %s, %s, %s,
                CASE WHEN %s = 'expired' THEN NOW() - interval '2 days' END, %s, %s,
                CASE WHEN %s THEN NOW() - interval '5 days' END, %s, %s,
                NOW() - interval '40 days', NOW() - interval '20 days')
        RETURNING id::text
        """,
        (source["id"], title, url, key or algorithm_a(title, url), status, status, deadline,
         description, hidden, by if hidden else None, reason if hidden else None),
    )[0][0]


def _state(job_id):
    return tuple(_sql(
        "SELECT status, deleted_at IS NOT NULL, deleted_by, deletion_reason FROM jobs"
        " WHERE id = %s", (job_id,))[0])


def _seen(job_id):
    return _sql("SELECT last_seen_at > NOW() - interval '1 hour' FROM jobs WHERE id = %s",
                (job_id,))[0][0]


def _observed(run_id):
    return _sql("SELECT observed FROM crawl_logs WHERE id = %s", (run_id,))[0][0]


def _run(source, crawl=None, prepare=None):
    """One crawl through the orchestrator; returns its id and the result its finish left."""
    finished = []

    async def scenario():
        orch = _orch()
        if crawl is not None:
            orch.crawl_source = crawl
        if prepare is not None:
            prepare(orch)
        finish = orch.finish_run

        async def recording(src, run_id, result, *, mode):
            finished.append(result)
            return await finish(src, run_id, result, mode=mode)

        orch.finish_run = recording
        run_id, started = await orch.start_manual_run(source)
        assert started
        await asyncio.wait_for(asyncio.gather(*list(orch._tasks)), 20)
        return run_id

    run_id = asyncio.run(scenario())
    return run_id, finished[0]


def _then(crawl, change):
    """The crawl, with `change` applied between its save and its finish."""
    async def changed(src, run):
        result = await crawl(src, run)
        change()
        return result
    return changed


def _in_tx(work, **cursor_args):
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor(**cursor_args) as cur:
            answer = work(cur)
        conn.commit()
        return answer
    finally:
        conn.close()


def _record(source, ids, *, counted=False, successful_read=True):
    run_id = _sql("INSERT INTO crawl_logs (source_id, status, message) VALUES (%s, 'ok', 'x')"
                  " RETURNING id::text", (source["id"],))[0][0]
    return _in_tx(lambda cur: _orch()._record_expiry(
        cur, source["id"], run_id, counted=counted, successful_read=successful_read,
        returned=0, not_open=ids))


# --- Restore ----------------------------------------------------------------------------------


@pytest.mark.parametrize("cls, report", [
    (SimpleCrawler, COMPLETE), (SimpleCrawler, PARTIAL),
    (SimpleRSSCrawler, PARTIAL), (SimpleAPICrawler, COMPLETE),
], ids=["html-counting", "html-read", "rss-read", "api-counting"])
def test_only_the_hidden_jobs_the_crawl_saw_are_restored(on, report, cls):
    source = _add_source()
    seen, unseen = _store(source, 1), _store(source, 2)
    run_id, result = _run(source, _listing_crawl([1], report, cls=cls))
    assert _lifecycle(run_id)["counted"] is (report is COMPLETE)
    assert (_state(seen), _state(unseen)) == (VISIBLE, HIDDEN)
    assert result["unsuppressed_ids"] == [seen]


def test_the_override_holds_the_rule_and_keeps_per_job_restore(live, monkeypatch):
    monkeypatch.setenv(job_check_mode.OVERRIDE_ENV, "1")
    source = _add_source()
    seen, unseen = _store(source, 1), _store(source, 2)
    _run(source, _listing_crawl([1], PARTIAL))
    assert (_state(seen), _state(unseen)) == (VISIBLE, HIDDEN)


def test_a_failed_crawl_restores_nothing(on):
    source = _add_source()
    job = _store(source, 1)
    crawl = _listing_crawl([1], PARTIAL)

    async def failing(src, run):
        return {**await crawl(src, run), "status": "fail"}

    _run_id, result = _run(source, failing)
    assert _seen(job) and _state(job) == HIDDEN
    assert result["unsuppressed_ids"] == []


def test_absence_expiry_runs_first_and_leaves_hidden_jobs_alone(live):
    source = _add_source()
    for n in (1, 2, 3):
        _store(source, n, hidden=False)
    gone = _store(source, 4, hidden=False)
    seen, unseen = _store(source, 5), _store(source, 6)
    _seen_long_ago()
    _counting_rows(source["id"])
    run_id, result = _run(source, _listing_crawl([1, 2, 3, 5], COMPLETE))
    assert _expiry_record(run_id) == (1, 0)
    assert (result["expired_ids"], result["unsuppressed_ids"]) == ([gone], [seen])
    assert (_state(seen), _state(unseen)) == (VISIBLE, HIDDEN)
    assert _lifecycle(run_id)["matched_active"] == 3


def test_a_job_due_today_is_restored(live):
    source = _add_source()
    job = _store(source, 1, deadline=_sql("SELECT CURRENT_DATE")[0][0])
    assert _record(source, [job]) == ([], [job])


def test_a_passed_deadline_or_an_expired_row_keeps_its_marker(on):
    source = _add_source()
    passed = _store(source, 1, deadline=PAST)
    closed = _store(source, 2, status="expired", deadline=PAST)
    _run_id, result = _run(source, _listing_crawl([1, 2], PARTIAL))
    assert _seen(passed) and _seen(closed)
    assert result["unsuppressed_ids"] == []
    assert _state(passed) == HIDDEN
    assert _state(closed) == ("expired", True, "system", REASON)
    expired = _store(source, 3, status="expired")
    assert _record(source, [passed, closed, expired]) == ([], [])


def test_another_sources_job_is_never_restored(live):
    source, other = _add_source(), _add_source("Other")
    theirs = _store(other, 1)
    _run(source, _listing_crawl([1], PARTIAL))
    assert _record(source, [theirs]) == ([], [])
    assert _state(theirs) == HIDDEN


@pytest.mark.parametrize("by, reason", OTHER_SUPPRESSION)
def test_other_suppression_is_never_cleared_or_matched(live, by, reason):
    source = _add_source()
    saved = _store(source, 1, by=by, reason=reason)
    listed = _store(source, 2, by=by, reason=reason)
    run_id, result = _run(source, _observing_crawl([_thin(2)], [_job(1)]))
    assert _observed(run_id) == 0 and not _seen(listed)
    assert result["unsuppressed_ids"] == []
    assert _record(source, [saved, listed]) == ([], [])
    assert _state(saved) == _state(listed) == ("active", True, by, reason)
    jobs, _turn, _day = _crawler(SimpleAPICrawler)._saved_jobs_for_reader(source["id"])
    assert job_pages.saved_listing_match(jobs, _job(1)["apply_url"]) is None


def test_suppression_changed_during_the_run_is_kept(live):
    source = _add_source()
    job = _store(source, 1)
    _run(source, _then(_listing_crawl([1], PARTIAL), lambda: _sql(
        "UPDATE jobs SET deleted_by = 'admin', deletion_reason = 'Duplicate'")))
    assert _state(job) == ("active", True, "admin", "Duplicate")


def test_a_source_deleted_during_the_run_gets_nothing_back(on):
    source = _add_source()
    job = _store(source, 1)
    _run_id, result = _run(source, _then(_listing_crawl([1], PARTIAL), lambda: _sql(
        "UPDATE sources SET status = 'deleted'")))
    assert result["unsuppressed_ids"] == [] and _state(job) == HIDDEN
    assert _in_tx(lambda cur: persist.observable_jobs(cur, source["id"])) == {}
    jobs, _turn, _day = _crawler(SimpleAPICrawler)._saved_jobs_for_reader(source["id"])
    assert job_pages.saved_listing_match(jobs, _job(1)["apply_url"]) is None


def test_restore_waits_for_a_source_delete_in_progress(live):
    from contracts.job_check_restore import restore_seen

    source = _add_source()
    job = _store(source, 1)
    deleting = psycopg2.connect(ADMIN_URL)
    answers = []
    try:
        with deleting.cursor() as cur:
            cur.execute("SELECT id FROM sources WHERE id = %s FOR UPDATE", (source["id"],))
            cur.execute("UPDATE sources SET status = 'deleted' WHERE id = %s", (source["id"],))
        worker = threading.Thread(target=lambda: answers.append(
            _in_tx(lambda c: restore_seen(c, source["id"], [job]))))
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive()
        deleting.commit()
        worker.join(10)
    finally:
        deleting.close()
    assert answers == [[]] and _state(job) == HIDDEN


def test_a_paused_source_restores_what_its_crawl_saw(live):
    source = _add_source(status="paused")
    job = _store(source, 1)
    _run(source, _listing_crawl([1], PARTIAL))
    assert _state(job) == VISIBLE


@pytest.mark.parametrize("deadline", [None, FUTURE])
def test_a_job_expired_by_the_rule_returns_on_sight(live, deadline):
    # Expiry by the rule clears its own marker, so the row is an ordinary expired job.
    source = _add_source()
    saved = _store(source, 1, status="expired", hidden=False, deadline=deadline)
    listed = _store(source, 2, status="expired", hidden=False, deadline=deadline)
    run_id, result = _run(source, _observing_crawl([_thin(2)], [_job(1)]))
    assert (_state(saved), _state(listed)) == (VISIBLE, VISIBLE)
    assert _expiry_record(run_id) == (0, 2)
    assert sorted(result["returned_ids"]) == sorted([saved, listed])
    assert result["unsuppressed_ids"] == []


def test_a_job_expired_by_the_rule_stays_expired_once_its_deadline_passed(live):
    source = _add_source()
    job = _store(source, 1, status="expired", hidden=False, deadline=PAST)
    _run(source, _observing_crawl([_thin(1)], [_job(1)]))
    assert _state(job) == ("expired", False, None, None)


# --- Observation ------------------------------------------------------------------------------


def test_an_observed_hidden_job_is_restored_outside_the_half_match_test(on):
    source = _add_source()
    for n in (1, 2, 3, 4):
        _store(source, n, hidden=False)
    jobs = [_store(source, n) for n in (5, 6, 7)]
    run_id, result = _run(source, _observing_crawl([_thin(n) for n in (1, 5, 6, 7)]))
    record = _lifecycle(run_id)
    assert _observed(run_id) == 4
    assert (record["active_at_start"], record["matched_active"], record["counted"]) == (
        4, 1, False)
    assert sorted(result["unsuppressed_ids"]) == sorted(jobs)
    assert all(_state(job) == VISIBLE for job in jobs)


def test_a_crawl_that_only_observed_hidden_jobs_restores_them(live):
    source = _add_source()
    job = _store(source, 1)
    _run(source, _observing_crawl([_thin(1)]))
    assert _state(job) == VISIBLE


@pytest.mark.parametrize("status", ["active", "expired"])
def test_a_visible_job_with_the_link_is_preferred(live, status):
    source = _add_source()
    hidden = _store(source, 1)
    visible = _store(source, 1, title="Programme Officer copy", status=status, hidden=False)
    run_id, result = _run(source, _observing_crawl([_thin(1)]))
    assert _observed(run_id) == 1
    assert _seen(visible) and not _seen(hidden)
    assert _state(hidden) == HIDDEN and result["unsuppressed_ids"] == []


def test_a_visible_job_closed_by_its_deadline_leaves_the_hidden_one(live):
    source = _add_source()
    closed = _store(source, 1, title="Old copy", status="expired", deadline=PAST, hidden=False)
    hidden = _store(source, 1)
    _run(source, _observing_crawl([_thin(1)]))
    assert _state(hidden) == VISIBLE and not _seen(closed)


def test_hidden_jobs_past_their_deadline_or_sharing_a_link_are_not_observed(live):
    source = _add_source()
    _store(source, 9, hidden=False)
    passed = _store(source, 1, deadline=PAST)
    twins = [_store(source, 2), _store(source, 2, title="Programme Officer twin")]
    run_id, _result = _run(source, _observing_crawl([_thin(1), _thin(2), _thin(9)]))
    assert _observed(run_id) == 1
    assert _lifecycle(run_id)["unrecorded"] == 0
    assert all(_state(job) == HIDDEN and not _seen(job) for job in [passed, *twins])


def test_observation_alone_writes_only_the_sighting(live):
    source = _add_source()
    job = _store(source, 1)
    query = "SELECT (to_jsonb(j) - 'last_seen_at')::text FROM jobs j"
    before = _sql(query)
    run_id, _started = _orch()._begin(source["id"], False)
    counts = _crawler().save_jobs([], source["id"], "Example", run_token=run_id,
                                  thin=[_thin(1)])
    assert (counts["observed"], counts["seen_active"], counts["not_open_ids"]) == (1, [], [job])
    assert _sql(query) == before and _seen(job)


# --- Each crawler -----------------------------------------------------------------------------


def test_an_html_crawl_restores_hidden_jobs_without_opening_their_pages(live, monkeypatch):
    source = _add_source()
    listed, admitted = _store(source, 1, description=""), _store(source, 2)
    run_id, opened = _html_crawl(source, [_thin(1), _job(2)], monkeypatch)
    assert opened == []
    assert _observed(run_id) == 1
    assert (_state(listed), _state(admitted)) == (VISIBLE, VISIBLE)
    assert _sql("SELECT count(*) FROM jobs")[0][0] == 2


def _serving(body, kind):
    async def fetch(url, *args, **kwargs):
        return Response(200, body, content_type=kind)
    return fetch


def _quiet(crawler):
    crawler.extraction_logger = None
    crawler.quality_scorer = None
    return crawler


def _feed_source(kind, url):
    source = _add_source(url=url)
    _sql("UPDATE sources SET source_type = %s WHERE id = %s", (kind, source["id"]))
    return {**source, "source_type": kind}


def test_an_rss_crawl_restores_the_hidden_job_it_saw(live):
    source = _feed_source("rss", "https://example.org/jobfeed")
    seen, unseen = _store(source, 1), _store(source, 2)
    due = (datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat()
    feed = ("<?xml version='1.0'?><rss version='2.0'><channel><title>Jobs</title><item>"
            "<title>Programme Officer 1</title><link>https://example.org/jobs/1</link>"
            f"<description>Location: Nairobi, Kenya. Deadline: {due}.</description>"
            "</item></channel></rss>")

    def prepare(orch):
        _quiet(orch.rss_crawler).fetch_feed_response = _serving(feed, "application/rss+xml")

    _run_id, result = _run(source, prepare=prepare)
    assert result["unsuppressed_ids"] == [seen]
    assert (_state(seen), _state(unseen)) == (VISIBLE, HIDDEN)


def test_an_api_crawl_restores_the_hidden_job_it_saw(live):
    source = _feed_source("api", "https://example.org/api/jobs")
    seen, unseen = _store(source, 1), _store(source, 2)
    body = json.dumps({"jobs": [{"title": "Programme Officer 1",
                                 "url": "https://example.org/jobs/1",
                                 "location": "Nairobi, Kenya"}]})

    def prepare(orch):
        _quiet(orch.api_crawler).fetch_api_response = _serving(body, "application/json")

    _run_id, result = _run(source, prepare=prepare)
    assert result["unsuppressed_ids"] == [seen]
    assert (_state(seen), _state(unseen)) == (VISIBLE, HIDDEN)


@pytest.mark.parametrize("location, observed", [("Kenya", 0), ("", 1)],
                         ids=["saved", "observed"])
def test_an_oracle_crawl_restores_a_hidden_job_without_its_detail(live, monkeypatch, location,
                                                                 observed):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 0)
    source = _feed_source("api", oracle_tests._AGRA)
    job = _store(source, 1, url=oracle_tests._apply("1"), description="Full advert. " * 100)
    rows = [oracle_tests._row("1", title="Listed title", location=location)]
    fetch = oracle_tests._Fetch({0: oracle_tests._page(rows, 1)})

    async def answer(url, headers=None, **kwargs):
        if url == oracle_tests._AGRA:
            return Response(200, oracle_tests._body("agra-listing.html"))
        return await fetch(Request(url))

    def prepare(orch):
        _quiet(orch.api_crawler).fetch_api_response = answer

    run_id, result = _run(source, prepare=prepare)
    assert not any("recruitingCEJobRequisitionDetails" in url for url in fetch.urls)
    assert _observed(run_id) == observed
    assert result["unsuppressed_ids"] == [job] and _state(job) == VISIBLE
    assert _sql("SELECT count(*) FROM jobs")[0][0] == 1


# --- off and report ---------------------------------------------------------------------------


def test_off_and_report_restore_the_whole_source_as_today(off):
    source = _add_source()
    seen, unseen = _store(source, 1), _store(source, 2)
    passed = _store(source, 3, deadline=PAST)
    admin = _store(source, 4, by="admin", reason="Duplicate")
    _run_id, result = _run(source, _listing_crawl([1], PARTIAL))
    assert sorted(result["unsuppressed_ids"]) == sorted([seen, unseen, passed])
    assert all(_state(job) == VISIBLE for job in (seen, unseen, passed))
    assert _state(admin) == ("active", True, "admin", "Duplicate")
    assert "restore_ids" not in result


def test_off_and_report_do_not_observe_hidden_jobs(off):
    source = _add_source()
    job = _store(source, 1)
    jobs, _turn, _day = _crawler(SimpleAPICrawler)._saved_jobs_for_reader(source["id"])
    assert job_pages.saved_listing_match(jobs, _job(1)["apply_url"]) is None
    run_id, _result = _run(source, _observing_crawl([_thin(1)]))
    assert _observed(run_id) == 0
    assert _state(job) == HIDDEN and not _seen(job)


# --- last_confirmed_at ------------------------------------------------------------------------

CLEAN = "https://example.org/jobs/1"
TRACKED = CLEAN + "?utm_source=newsletter"


def _confirmed(source, url):
    job = _store(source, 1, url=url, hidden=False,
                 key=algorithm_b("Programme Officer 1", url, "REF-1"))
    _sql("UPDATE jobs SET last_confirmed_at = NOW(), last_checked_at = NOW(),"
         " link_status = 'ok' WHERE id = %s", (job,))
    return job


def _checks(job):
    return tuple(_sql("SELECT apply_url, last_confirmed_at IS NULL, last_checked_at IS NULL,"
                      " link_status IS NULL FROM jobs WHERE id = %s", (job,))[0])


def _save(source, **fields):
    candidate = {"title": "Programme Officer 1", "apply_url": CLEAN, "admitted": True, **fields}
    return _in_tx(lambda cur: persist.persist_candidate(
        cur, candidate, observed_at=datetime.now(timezone.utc), heuristics=False,
        reference="REF-1", source_id=source["id"]))


def test_a_changed_apply_url_clears_last_confirmed_at(live):
    job_check_mode.set_schema_ready_for_tests(None)
    source = _add_source()
    job = _confirmed(source, TRACKED)
    assert _save(source) == "updated"
    assert _checks(job) == (CLEAN, True, True, True)


def test_the_same_apply_url_keeps_last_confirmed_at(live):
    job_check_mode.set_schema_ready_for_tests(None)
    source = _add_source()
    job = _confirmed(source, CLEAN)
    assert _save(source, city="Mombasa") == "updated"
    _in_tx(lambda cur: persist._update(cur, job, {"apply_url": CLEAN}))
    assert _checks(job) == (CLEAN, False, False, False)


def test_the_workday_backfill_clears_last_confirmed_at():
    from scripts import backfill_workday_apply_urls as backfill

    job_check_mode.set_schema_ready_for_tests(None)
    source = _add_source()
    job = _confirmed(source, TRACKED)

    def apply(cur):
        cur.execute(backfill.update_sql(cur), {"id": job, "apply_url": CLEAN,
                                               "canonical_hash": "new-key",
                                               "old_apply_url": TRACKED})
        return cur.rowcount

    assert _in_tx(apply, cursor_factory=RealDictCursor) == 1
    assert _checks(job) == (CLEAN, True, True, True)


def test_without_the_migration_a_changed_apply_url_is_saved_as_today():
    rollback = MIGRATIONS / "held" / "pjc_job_check_rollback.sql"
    migrate = _migrate_runner()
    migrate._run_psql_file(ADMIN_URL, rollback)
    try:
        job_check_mode.set_schema_ready_for_tests(None)
        source = _add_source()
        job = _store(source, 1, url=TRACKED, hidden=False,
                     key=algorithm_b("Programme Officer 1", TRACKED, "REF-1"))
        assert _save(source) == "updated"
        assert _sql("SELECT apply_url FROM jobs WHERE id = %s", (job,))[0][0] == CLEAN
    finally:
        migrate._run_psql_file(ADMIN_URL, _migration())


# --- Content of a hidden job ------------------------------------------------------------------


def _day(offset):
    return (_sql("SELECT CURRENT_DATE")[0][0] + timedelta(days=offset)).isoformat()


def _content(job_id):
    return tuple(_sql("SELECT deadline::text, city, description FROM jobs WHERE id = %s",
                      (job_id,))[0])


def _saving(rows, *, status="ok"):
    async def crawl(src, run):
        counts = await run.save(_crawler().save_jobs, [dict(r) for r in rows], src["id"],
                                src["org_name"])
        return {"status": status, "message": "Found jobs",
                "listing": COMPLETE if status == "ok" else PARTIAL,
                "counts": {"found": len(rows), **counts}, "valid": len(rows)}
    return crawl


@pytest.mark.parametrize("status", ["active", "expired"])
def test_a_hidden_job_whose_passed_deadline_is_extended_comes_back(on, status):
    source = _add_source()
    job = _store(source, 1, status=status, deadline=_day(-10))
    later = _day(30)
    between = []
    run_id, result = _run(source, _then(_saving([{**_job(1), "deadline": later}]),
                                        lambda: between.append(_state(job))))
    assert between == [HIDDEN], "active again, and the marker stays until the finish"
    assert _state(job) == VISIBLE and _content(job)[0] == later
    assert result["unsuppressed_ids"] == [job]
    assert (result["updated_ids"], result["returned_ids"]) == ([], [])
    assert _lifecycle(run_id)["matched_active"] == 0


def test_a_hidden_jobs_changed_content_is_stored_with_the_marker_kept(on):
    source = _add_source()
    job = _store(source, 1)
    before = _sql("SELECT deleted_at, canonical_hash FROM jobs WHERE id = %s", (job,))
    run_id, _started = _orch()._begin(source["id"], False)
    row = {**_job(1), "city": "Mombasa", "description": "A newer description of the role."}
    counts = _crawler().save_jobs([dict(row)], source["id"], "Example", run_token=run_id)
    assert (counts["updated"], counts["skipped"], counts["unrecorded"]) == (1, 0, 0)
    assert (counts["seen_active"], counts["not_open_ids"]) == ([], [job])
    assert counts["updated_ids"] == []
    assert _content(job)[1:] == ("Mombasa", "A newer description of the role.")
    assert _state(job) == HIDDEN and _seen(job)
    assert _sql("SELECT deleted_at, canonical_hash FROM jobs WHERE id = %s", (job,)) == before

    again = _crawler().save_jobs([dict(row)], source["id"], "Example", run_token=run_id)
    assert (again["updated"], again["skipped"], again["failed"]) == (0, 0, 0)
    assert (again["seen_active"], again["not_open_ids"]) == ([], [job])
    assert _state(job) == HIDDEN


def test_a_job_left_hidden_by_the_finish_is_not_announced(live):
    source = _add_source()
    job = _store(source, 1, status="expired", deadline=_day(-10))
    rows = [{**_job(1), "deadline": _day(30)}]
    _run_id, result = _run(source, _saving(rows, status="fail"))
    assert _state(job) == HIDDEN
    assert (result["updated_ids"], result["returned_ids"], result["unsuppressed_ids"]) == (
        [], [], [])
    _run_id, result = _run(source, _saving(rows))
    assert _state(job) == VISIBLE and result["unsuppressed_ids"] == [job]


@pytest.mark.parametrize("by, reason", [("admin", "Duplicate"), ("system", "Source deleted")])
def test_other_suppression_takes_no_content(live, by, reason):
    source = _add_source()
    job = _store(source, 1, status="expired", deadline=PAST, by=by, reason=reason)
    _run(source, _saving([{**_job(1), "deadline": _day(30), "city": "Mombasa"}]))
    assert _content(job) == (PAST, None, "Stored description")
    assert _state(job) == ("expired", True, by, reason)


def _direct(source, **fields):
    candidate = {"title": "Programme Officer 1", "apply_url": CLEAN, "admitted": True, **fields}
    not_open = []
    outcome = _in_tx(lambda cur: persist.persist_candidate(
        cur, candidate, observed_at=datetime.now(timezone.utc), heuristics=False,
        source_id=source["id"], seen=[], not_open=not_open))
    return outcome, not_open


def test_the_writer_stores_no_content_under_a_deleted_source(live):
    source = _add_source(status="deleted")
    job = _store(source, 1)
    assert _direct(source, city="Mombasa") == ("seen_again", [job])
    assert _content(job)[1] is None and _state(job) == HIDDEN


def test_suppression_between_the_read_and_the_write_takes_no_content(live, monkeypatch):
    source = _add_source()
    job = _store(source, 1)
    real = persist._update

    def raced(*args, **kwargs):
        _sql("UPDATE jobs SET deleted_by = 'admin', deletion_reason = 'Duplicate'")
        return real(*args, **kwargs)

    monkeypatch.setattr(persist, "_update", raced)
    assert _direct(source, city="Mombasa") == ("seen_again", [job])
    assert _content(job)[1] is None
    assert _state(job) == ("active", True, "admin", "Duplicate")


def test_off_and_report_store_no_content_on_a_hidden_job(off):
    source = _add_source()
    job = _store(source, 1)
    assert _direct(source, city="Mombasa") == ("seen_again", [job])
    assert _content(job)[1] is None


def test_an_html_crawl_reads_an_extension_shown_only_on_the_job_page(live, monkeypatch):
    source = _add_source()
    job = _store(source, 1, status="expired", deadline=_day(-2))
    admin = _store(source, 2, deadline=_day(-2), by="admin", reason="Duplicate")
    later = _day(30)
    _run_id, opened = _html_crawl(source, [_thin(1), _thin(2)], monkeypatch,
                                  page_fields={"location_raw": "Nairobi, Kenya",
                                               "deadline": later})
    assert opened == [CLEAN]
    assert _state(job) == VISIBLE and _content(job)[0] == later
    assert _state(admin) == ("active", True, "admin", "Duplicate")


def test_a_job_hidden_after_the_save_read_it_is_restored(on):
    source = _add_source()
    job = _store(source, 1, hidden=False)
    run_id, result = _run(source, _then(_listing_crawl([1], PARTIAL), lambda: _sql(
        "UPDATE jobs SET deleted_at = NOW(), deleted_by = 'system', deletion_reason = %s",
        (REASON,))))
    assert _lifecycle(run_id)["matched_active"] == 1
    assert _state(job) == VISIBLE and result["unsuppressed_ids"] == [job]
