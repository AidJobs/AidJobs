"""Crawl restore and observation under the per-job confirmation rule (contract §6 and §8 Case C;
plan 8.8). No database; the PostgreSQL tests are in test_job_check_restore_db.py."""
import asyncio
import importlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import orchestrator
from contracts import d7, job_check_mode, organisations, persist
from contracts.expiry import EXPIRE_BY_ABSENCE_SQL, RETURN_ON_SIGHT_SQL
from contracts.identity import algorithm_a, algorithm_b
from contracts.reader import Response
from crawler_v2 import job_pages
from crawler_v2 import simple_crawler as simple_crawler_module
from crawler_v2.api_crawler import SimpleAPICrawler
from crawler_v2.rss_crawler import SimpleRSSCrawler
from crawler_v2.run_handle import RunHandle
from crawler_v2.simple_crawler import SimpleCrawler
from tests import test_oracle as oracle_tests

BACKEND = Path(__file__).resolve().parents[1]
WHEN = datetime(2027, 1, 20, 9, 0, tzinfo=timezone.utc)
TODAY = WHEN.date()
TITLE = "Programme Officer"
URL = "https://example.org/jobs/1"
MARKER = {"deleted_at": WHEN - timedelta(days=3), "deleted_by": "system",
          "deletion_reason": job_check_mode.HIDDEN_REASON}
OTHER_SUPPRESSION = [
    pytest.param({"deleted_by": "admin", "deletion_reason": "Duplicate"}, id="admin"),
    pytest.param({"deleted_by": "admin", "deletion_reason": job_check_mode.HIDDEN_REASON},
                 id="admin-with-the-rules-reason"),
    pytest.param({"deleted_by": "system", "deletion_reason": "Source deleted"},
                 id="source-deleted"),
    pytest.param({"deleted_by": "system", "deletion_reason": "Organization cleanup: x"},
                 id="other-system-reason"),
    pytest.param({"deleted_by": None, "deletion_reason": None}, id="no-reason"),
]
ON = [job_check_mode.LIVE, job_check_mode.HOLD]
OFF = [job_check_mode.OFF, job_check_mode.REPORT]
TODAYS_OBSERVABLE_SQL = (
    "SELECT id, apply_url, status, deadline, deleted_at FROM jobs"
    " WHERE source_id = %s AND deleted_at IS NULL AND status IN ('active', 'expired')"
)


def _flat(sql):
    return " ".join(sql.split())


def _restore():
    return importlib.import_module("contracts.job_check_restore")


@pytest.fixture(autouse=True)
def _no_optional_columns(monkeypatch):
    monkeypatch.setattr(d7, "_d7_columns_ready", False)
    monkeypatch.setattr(organisations, "_organisation_id_columns_ready", False)


def _mode(monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)


@pytest.fixture(params=ON)
def on(request, monkeypatch):
    _mode(monkeypatch, request.param)
    return request.param


@pytest.fixture(params=OFF)
def off(request, monkeypatch):
    _mode(monkeypatch, request.param)
    return request.param


class Cursor:
    """Answers reads from stored rows the way the database filters them."""

    def __init__(self, rows=(), restored=(), expired=(), fail_on=None, guard_holds=True):
        self.guard_holds = guard_holds
        self.rows = [dict(row) for row in rows]
        self.restored = list(restored)
        self.expired = list(expired)
        self.fail_on = fail_on
        self.statements = []
        self.rowcount = 1
        self._last = ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._last = _flat(sql)
        self.statements.append((self._last, params))
        if self.fail_on and self.fail_on in self._last:
            raise RuntimeError("statement failed")

    def fetchall(self):
        sql = self._last
        if sql == _flat(EXPIRE_BY_ABSENCE_SQL):
            return [(job_id,) for job_id in self.expired]
        if sql.startswith("UPDATE jobs") and "deleted_at = NULL" in sql:
            return [(job_id,) for job_id in self.restored]
        if not sql.startswith("SELECT"):
            return []
        if "canonical_hash = ANY" in sql:
            return [dict(row) for row in self.rows]
        if "deleted_at IS NULL" in sql:
            return [{k: row.get(k) for k in ("id", "apply_url", "status", "deadline",
                                             "deleted_at")}
                    for row in self.rows if row.get("deleted_at") is None]
        if job_check_mode.HIDDEN_REASON in sql:
            return [dict(row) for row in self.rows
                    if row.get("deleted_at") is not None and row.get("deleted_by") == "system"
                    and row.get("deletion_reason") == job_check_mode.HIDDEN_REASON]
        return []

    def fetchone(self):
        sql = self._last
        if sql.endswith("RETURNING jobs.id"):
            return ("hidden-1",) if self.guard_holds else None
        if "FROM sources" in sql:
            return ("active",)
        if "ran_at::date FROM crawl_logs" in sql:
            return (TODAY,)
        if "RETURNING id, active_at_start" in sql:
            return ("run-1", 0)
        if sql.startswith("UPDATE jobs SET status"):
            return ("hidden-1",)
        return None

    def sqls(self):
        return [sql for sql, _p in self.statements]


class Conn:
    def __init__(self, cursor):
        self.cur = cursor
        self.commits = 0

    def cursor(self):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def close(self):
        pass


def _stored(job_id="job-1", url=URL, title=TITLE, **fields):
    row = {name: None for name in persist.LOAD_COLUMNS}
    row.update({"id": job_id, "canonical_hash": algorithm_a(title, url), "title": title,
                "apply_url": url, "advert_language": "en", "work_modality": "unknown",
                "status": "active", "source_id": "src-1"})
    row.update(fields)
    return row


def _hidden(job_id="hidden-1", **fields):
    return _stored(job_id, **{**MARKER, **fields})


def _observe(rows, url=URL):
    by_link = {}
    for row in rows:
        by_link.setdefault(persist.observation_link(row["apply_url"]), []).append(row)
    cursor, seen, not_open, returned = Cursor(), [], [], []
    outcome = persist.observe_known(
        cursor, {"title": TITLE, "apply_url": url}, by_link, observed_at=WHEN,
        source_id="src-1", open_on=TODAY, seen=seen, not_open=not_open, returned=returned,
    )
    return outcome, cursor.statements, seen, not_open


# --- Observation ------------------------------------------------------------------------------


def test_a_job_hidden_by_the_rule_is_observed_as_not_open(on):
    outcome, statements, seen, not_open = _observe([_hidden()])
    assert outcome == "observed"
    assert statements == [("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (WHEN, "hidden-1"))]
    assert (seen, not_open) == ([], ["hidden-1"])


def test_a_hidden_job_due_today_is_still_observed(on):
    assert _observe([_hidden(deadline=TODAY)])[0] == "observed"


def test_a_visible_job_is_preferred_to_a_hidden_one(on):
    outcome, statements, seen, not_open = _observe([_hidden(), _stored("visible")])
    assert outcome == "observed"
    assert statements[0][1] == (WHEN, "visible")
    assert (seen, not_open) == (["visible"], [])


def test_a_visible_job_expired_by_absence_is_preferred_too(on):
    outcome, _statements, _seen, not_open = _observe(
        [_hidden(), _stored("visible", status="expired")])
    assert (outcome, not_open) == ("observed", ["visible"])


def test_two_visible_jobs_stay_ambiguous_beside_a_hidden_one(on):
    outcome, statements, _seen, _not_open = _observe([_stored("a"), _stored("b"), _hidden()])
    assert (outcome, statements) == ("ambiguous", [])


def test_a_visible_job_closed_by_its_deadline_leaves_the_hidden_one(on):
    closed = _stored("closed", status="expired", deadline=TODAY - timedelta(days=1))
    outcome, _statements, _seen, not_open = _observe([closed, _hidden()])
    assert (outcome, not_open) == ("observed", ["hidden-1"])


def test_two_hidden_jobs_with_the_link_observe_neither(on):
    # 'ambiguous' would stop the crawl counting; hidden jobs stay outside absence expiry.
    outcome, statements, seen, not_open = _observe([_hidden("a"), _hidden("b")])
    assert (outcome, statements, seen, not_open) == ("ineligible", [], [], [])


@pytest.mark.parametrize("fields", [
    {"deadline": TODAY - timedelta(days=1)},
    {"status": "expired", "deadline": TODAY - timedelta(days=1)},
    {"status": "expired"},
])
def test_a_hidden_job_that_is_not_open_is_not_observed(on, fields):
    outcome, statements, seen, not_open = _observe([_hidden(**fields)])
    assert (outcome, statements, seen, not_open) == ("ineligible", [], [], [])


@pytest.mark.parametrize("fields", OTHER_SUPPRESSION)
def test_other_suppression_is_never_observed(on, fields):
    outcome, statements, seen, not_open = _observe([_hidden(**fields)])
    assert (outcome, statements, seen, not_open) == ("ineligible", [], [], [])


def test_off_and_report_never_observe_a_hidden_job(off):
    outcome, statements, seen, not_open = _observe([_hidden()])
    assert (outcome, statements, seen, not_open) == ("ineligible", [], [], [])


def test_off_and_report_read_observable_jobs_as_today(off):
    cursor = Cursor([_stored(), _hidden()])
    by_link = persist.observable_jobs(cursor, "src-1")
    assert cursor.statements == [(TODAYS_OBSERVABLE_SQL, ("src-1",))]
    assert [row["id"] for row in by_link[persist.observation_link(URL)]] == ["job-1"]


def test_observable_jobs_adds_the_jobs_hidden_by_the_rule(on):
    admin = _hidden("admin", deleted_by="admin")
    cursor = Cursor([_stored(), _hidden(), admin])
    by_link = persist.observable_jobs(cursor, "src-1")
    assert cursor.statements[0] == (TODAYS_OBSERVABLE_SQL, ("src-1",))
    assert [row["id"] for row in by_link[persist.observation_link(URL)]] == ["job-1", "hidden-1"]
    extra = cursor.statements[1][0]
    assert _flat(job_check_mode.hidden_marker_sql("j")) in extra
    assert "'deleted'" in extra, "jobs of a deleted source are left out"


def test_observable_jobs_reads_tuple_rows(on):
    restore = _restore()
    row = _hidden()

    class Tuples(Cursor):
        def fetchall(self):
            if self._last == _flat(restore.HIDDEN_OBSERVABLE_SQL):
                return [tuple(row[name] for name in restore.HIDDEN_OBSERVABLE_COLUMNS)]
            return []

    by_link = persist.observable_jobs(Tuples(), "src-1")
    [loaded] = by_link[persist.observation_link(URL)]
    assert _observe([loaded])[3] == ["hidden-1"]


# --- The save path ----------------------------------------------------------------------------


def _persist(stored, **candidate):
    cursor, seen, not_open = Cursor([stored]), [], []
    outcome = persist.persist_candidate(
        cursor, {"title": TITLE, "apply_url": URL, "admitted": True, **candidate},
        observed_at=WHEN, heuristics=False, source_id="src-1", seen=seen, not_open=not_open,
        open_on=TODAY,
    )
    return outcome, cursor.statements, seen, not_open


def _save_hidden(stored, *, batch=False, guard_holds=True, **candidate):
    cursor = Cursor([stored], guard_holds=guard_holds)
    lists = {"seen": [], "not_open": [], "recorded": [], "returned": []}
    row = {"title": TITLE, "apply_url": URL, "admitted": True, **candidate}
    careers = row.pop("careers_url", None)
    loaded = persist.SaveBatch.load(cursor, persist.batch_keys([row])) if batch else None
    outcome = persist.persist_candidate(
        cursor, row, observed_at=WHEN, heuristics=False, source_id="src-1", open_on=TODAY,
        careers_url=careers, batch=loaded, **lists,
    )
    writes = [(sql, params) for sql, params in cursor.statements if sql.startswith("UPDATE")]
    return outcome, writes, lists


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("candidate, expected", [({}, "unchanged"),
                                                 ({"city": "Mombasa"}, "updated")])
def test_a_hidden_job_is_saved_as_case_a_or_b_under_its_marker(on, batch, candidate, expected):
    guard = _flat(_restore().STILL_HIDDEN_SQL)
    outcome, writes, lists = _save_hidden(_hidden(), batch=batch, **candidate)
    assert outcome == expected
    [(sql, params)] = writes
    assert sql.endswith("WHERE id = %s " + guard)
    assert "deleted_at" not in sql.split("WHERE")[0]
    assert list(params)[-2:] == ["hidden-1", "src-1"]
    assert ("city = %s" in sql) is bool(candidate)
    assert lists == {"seen": [], "not_open": ["hidden-1"], "recorded": [], "returned": []}


def test_the_guard_holds_the_write_to_the_marker_and_a_live_source():
    guard = _flat(_restore().STILL_HIDDEN_SQL)
    assert _flat(job_check_mode.hidden_marker_sql("jobs")) in guard
    assert "jobs.source_id = %s" in guard
    assert "s.status IS DISTINCT FROM 'deleted'" in guard


def test_an_extended_deadline_on_a_hidden_job_is_stored_and_not_announced(on):
    stored = _hidden(status="expired", deadline=TODAY - timedelta(days=5))
    later = (TODAY + timedelta(days=20)).isoformat()
    outcome, writes, lists = _save_hidden(stored, deadline=later)
    assert outcome == "updated"
    assert "deadline = %s" in writes[0][0] and later in writes[0][1]
    assert writes[1][0] == _flat(RETURN_ON_SIGHT_SQL)
    assert lists == {"seen": [], "not_open": ["hidden-1"], "recorded": [], "returned": []}


def test_a_healed_apply_url_on_a_hidden_job_is_guarded_too(on):
    legacy = "https://nature.wd108.myworkdayjobs.com/job/City/Role_JR1"
    outcome, writes, lists = _save_hidden(
        _hidden(url=legacy), apply_url=legacy,
        careers_url="https://nature.wd108.myworkdayjobs.com/ExternalCareers")
    assert outcome == "updated"
    assert "apply_url = %s" in writes[0][0]
    assert writes[0][0].endswith(_flat(_restore().STILL_HIDDEN_SQL))
    assert (lists["not_open"], lists["recorded"]) == (["hidden-1"], [])


@pytest.mark.parametrize("candidate", [{}, {"city": "Mombasa"}])
def test_a_marker_lost_before_the_write_leaves_only_the_sighting(on, candidate):
    outcome, writes, lists = _save_hidden(_hidden(status="expired"), guard_holds=False,
                                          **candidate)
    assert outcome == "seen_again"
    assert len(writes) == 2
    assert writes[1] == ("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (WHEN, "hidden-1"))
    assert lists == {"seen": [], "not_open": ["hidden-1"], "recorded": [], "returned": []}


@pytest.mark.parametrize("fields", OTHER_SUPPRESSION)
def test_other_suppression_is_still_case_c(on, fields):
    outcome, writes, lists = _save_hidden(_hidden(**fields), city="Mombasa")
    assert outcome == "seen_again"
    assert writes == [("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (WHEN, "hidden-1"))]
    assert lists["not_open"] == ["hidden-1"]


def test_another_sources_hidden_job_is_still_case_c(on):
    outcome, writes, lists = _save_hidden(_hidden(source_id="src-2"), city="Mombasa")
    assert outcome == "seen_again" and len(writes) == 1
    assert (lists["seen"], lists["not_open"]) == ([], [])


def test_off_and_report_keep_case_c_for_a_hidden_job(off):
    outcome, writes, _lists = _save_hidden(_hidden(), city="Mombasa")
    assert outcome == "seen_again"
    assert writes == [("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (WHEN, "hidden-1"))]


# --- last_confirmed_at ------------------------------------------------------------------------

CLEAR = ("last_confirmed_at = CASE WHEN apply_url IS DISTINCT FROM %s"
         " THEN NULL ELSE last_confirmed_at END")
TODAYS_URL_UPDATE = (
    "UPDATE jobs SET apply_url = %s, last_seen_at = %s, updated_at = %s,"
    " last_checked_at = CASE WHEN apply_url IS DISTINCT FROM %s"
    " THEN NULL ELSE last_checked_at END,"
    " link_status = CASE WHEN apply_url IS DISTINCT FROM %s THEN NULL ELSE link_status END"
    " WHERE id = %s"
)


def _change_url(cursor):
    persist._update(cursor, "job-1", {"apply_url": URL, "last_seen_at": WHEN,
                                      "updated_at": WHEN})
    return next((sql, params) for sql, params in cursor.statements if sql.startswith("UPDATE"))


@pytest.mark.parametrize("mode", ON + OFF)
def test_a_changed_apply_url_clears_last_confirmed_at_when_the_column_exists(monkeypatch, mode):
    _mode(monkeypatch, mode)
    job_check_mode.set_schema_ready_for_tests(True)
    sql, params = _change_url(Cursor())
    assert CLEAR in sql
    assert "last_checked_at = CASE" in sql and "link_status = CASE" in sql
    assert list(params) == [URL, WHEN, WHEN, URL, URL, URL, "job-1"]


@pytest.mark.parametrize("mode", ON + OFF)
def test_without_the_column_the_update_is_todays(monkeypatch, mode):
    _mode(monkeypatch, mode)
    job_check_mode.set_schema_ready_for_tests(False)
    cursor = Cursor()
    _change_url(cursor)
    assert cursor.statements == [(TODAYS_URL_UPDATE, [URL, WHEN, WHEN, URL, URL, "job-1"])]


def test_an_update_without_the_apply_url_neither_probes_nor_clears():
    job_check_mode.set_schema_ready_for_tests(None)
    cursor = Cursor()
    persist._update(cursor, "job-1", {"city": "Mombasa"})
    assert cursor.statements == [("UPDATE jobs SET city = %s WHERE id = %s", ["Mombasa", "job-1"])]


def test_the_writer_clears_last_confirmed_at_through_a_real_match():
    job_check_mode.set_schema_ready_for_tests(True)
    tracked = URL + "?utm_source=newsletter"
    stored = _stored(url=tracked, canonical_hash=algorithm_b(TITLE, tracked, "REF-1"))
    cursor = Cursor([stored])
    outcome = persist.persist_candidate(
        cursor, {"title": TITLE, "apply_url": URL, "admitted": True}, observed_at=WHEN,
        heuristics=False, reference="REF-1", source_id="src-1",
    )
    statements = cursor.statements
    assert outcome == "updated"
    assert any(CLEAR in sql for sql, _p in statements)


def test_a_failed_schema_lookup_in_report_mode_does_not_fail_the_save(monkeypatch):
    _mode(monkeypatch, job_check_mode.REPORT)
    job_check_mode.set_schema_ready_for_tests(None)
    cursor = Cursor(fail_on="job_check_days")
    sql, _params = _change_url(cursor)
    assert "ROLLBACK TO SAVEPOINT job_check_schema" in cursor.sqls()
    assert sql == TODAYS_URL_UPDATE


def test_a_failed_schema_lookup_when_switched_on_fails_that_save(on):
    job_check_mode.set_schema_ready_for_tests(None)
    with pytest.raises(RuntimeError):
        _change_url(Cursor(fail_on="job_check_days"))


def test_the_workday_backfill_clears_last_confirmed_at_too():
    from scripts import backfill_workday_apply_urls as backfill

    job_check_mode.set_schema_ready_for_tests(False)
    assert backfill.update_sql(Cursor()) == backfill.UPDATE_SQL
    job_check_mode.set_schema_ready_for_tests(True)
    sql = _flat(backfill.update_sql(Cursor()))
    assert ("last_confirmed_at = CASE WHEN apply_url IS DISTINCT FROM %(apply_url)s"
            " THEN NULL ELSE last_confirmed_at END") in sql
    assert sql.index("last_confirmed_at") < sql.index("WHERE")


# --- The finish -------------------------------------------------------------------------------


def _orch(cursor=None):
    orch = object.__new__(orchestrator.CrawlerOrchestrator)
    orch._get_db_conn = lambda: Conn(cursor)
    orch._update_source = lambda *a, **k: None
    return orch


def _record(cursor, *, counted=False, successful_read=True, **kwargs):
    return _orch()._record_expiry(cursor, "src-1", "run-1", counted=counted,
                                  successful_read=successful_read, returned=0, **kwargs)


def test_restore_clears_only_the_given_ids_after_absence_expiry(on):
    restore = _restore()
    cursor = Cursor(restored=["b"], expired=["gone"])
    assert _record(cursor, counted=True, not_open={"b", "a"}) == (["gone"], ["b"])
    sqls = cursor.sqls()
    assert sqls.index(_flat(EXPIRE_BY_ABSENCE_SQL)) < sqls.index(_flat(restore.RESTORE_SEEN_SQL))
    assert _flat(d7.UNSUPPRESS_SOURCE_SQL) not in sqls
    params = dict(cursor.statements)[_flat(restore.RESTORE_SEEN_SQL)]
    assert params == {"source_id": "src-1", "ids": ["a", "b"]}


def test_the_restore_statement_is_limited_to_open_jobs_hidden_by_the_rule():
    sql = _flat(_restore().RESTORE_SEEN_SQL)
    assert _flat(job_check_mode.hidden_job_sql("j")) in sql
    assert "j.source_id = %(source_id)s" in sql
    assert "j.id = ANY(%(ids)s::uuid[])" in sql
    assert "s.status IS DISTINCT FROM 'deleted'" in sql
    assert "status" not in sql.split("WHERE")[0], "lifecycle is not written"


def test_a_successful_read_that_does_not_count_restores(on):
    assert _record(Cursor(restored=["a"]), not_open=["a"]) == ([], ["a"])


def test_a_run_that_neither_counted_nor_read_restores_nothing(on):
    cursor = Cursor(restored=["a"])
    assert _record(cursor, successful_read=False, not_open=["a"]) == ([], [])
    assert not any(sql.startswith("UPDATE jobs") for sql in cursor.sqls())


@pytest.mark.parametrize("kwargs", [{}, {"not_open": []}, {"not_open": None}])
def test_no_ids_restore_nothing_and_never_fall_back_to_d7(on, kwargs):
    cursor = Cursor(restored=["a"])
    assert _record(cursor, counted=True, **kwargs) == ([], [])
    assert _flat(d7.UNSUPPRESS_SOURCE_SQL) not in cursor.sqls()
    assert not any("deleted_at = NULL" in sql for sql in cursor.sqls())


def test_the_override_turns_live_into_hold_and_keeps_per_job_restore(monkeypatch):
    _mode(monkeypatch, job_check_mode.LIVE)
    monkeypatch.setenv(job_check_mode.OVERRIDE_ENV, "1")
    cursor = Cursor(restored=["a"])
    assert _record(cursor, not_open=["a"]) == ([], ["a"])
    assert _flat(d7.UNSUPPRESS_SOURCE_SQL) not in cursor.sqls()


def test_a_failed_restore_is_rolled_back_alone(on):
    cursor = Cursor(expired=["gone"], fail_on="deleted_at = NULL")
    assert _record(cursor, counted=True, not_open=["a"]) == (["gone"], [])
    assert "ROLLBACK TO SAVEPOINT run_unsuppress" in cursor.sqls()
    assert _flat(d7.UNSUPPRESS_SOURCE_SQL) not in cursor.sqls()
    assert cursor.statements[-1][1] == (1, 0, "run-1")


@pytest.mark.parametrize("kwargs", [{}, {"not_open": ["a"]}])
def test_off_and_report_restore_the_whole_source_as_today(off, kwargs):
    cursor = Cursor(restored=["a", "b"])
    assert _record(cursor, **kwargs) == ([], ["a", "b"])
    assert cursor.statements == [
        ("SAVEPOINT run_unsuppress", None),
        (_flat(d7.UNSUPPRESS_SOURCE_SQL), {"source_id": "src-1"}),
        ("RELEASE SAVEPOINT run_unsuppress", None),
        ("UPDATE crawl_logs SET expired = %s, returned = %s WHERE id = %s", (0, 0, "run-1")),
    ]


def _close(orch, not_open=("a",), result=None, seen_active=()):
    run = RunHandle("run-1", "src-1")
    run.not_open.update(not_open)
    run.seen_active.update(seen_active)
    result = result if result is not None else {
        "status": "ok", "message": "Found 1 jobs", "valid": 1, "counts": {"found": 1}}

    async def finish_run(source, run_id, result, *, mode):
        return orch._finish(source["id"], run_id, result, mode=mode)

    orch.finish_run = finish_run
    asyncio.run(orch._close_run({"id": "src-1"}, run, result, "normal"))
    return result


def test_closing_a_run_restores_its_not_open_ids_into_unsuppressed_ids(on):
    cursor = Cursor(restored=["a"])
    result = _close(_orch(cursor), not_open=("a", "c"))
    assert result["unsuppressed_ids"] == ["a"]
    assert dict(cursor.statements)[_flat(_restore().RESTORE_SEEN_SQL)]["ids"] == ["a", "c"]
    assert orchestrator.crawl_changed_catalogue(result) is True


def test_closing_a_run_also_offers_the_ids_it_saw_open(on):
    cursor = Cursor(restored=["v"])
    result = _close(_orch(cursor), not_open=("a",), seen_active=("v",))
    assert dict(cursor.statements)[_flat(_restore().RESTORE_SEEN_SQL)]["ids"] == ["a", "v"]
    assert (result["unsuppressed_ids"], result["matched_active"]) == (["v"], 1)


def test_closing_a_failed_run_restores_nothing(on):
    cursor = Cursor(restored=["a"])
    result = _close(_orch(cursor), result={"status": "fail", "valid": 1, "counts": {}})
    assert result["unsuppressed_ids"] == []


def test_off_and_report_close_a_run_exactly_as_today(off):
    orch, calls = _orch(Cursor()), []

    def record(cur, source_id, run_id, *, counted, successful_read, returned):
        calls.append((counted, successful_read, returned))
        return [], []

    orch._record_expiry = record
    result = _close(orch, seen_active=("v",))
    assert calls == [(False, True, 0)]
    assert set(result) == {"status", "message", "valid", "counts", "matched_active", "returned",
                           "created_ids", "updated_ids", "returned_ids", "expired_ids",
                           "unsuppressed_ids"}


# --- Job pages and API details ----------------------------------------------------------------


def _known(job_id, **fields):
    fields.setdefault("hidden", False)
    return job_pages.saved_job(job_id, None, title=TITLE, description_chars=900, **fields)


def _match(*jobs):
    return job_pages.saved_listing_match({job_pages.link_key(URL): list(jobs)}, URL)


def test_api_readers_match_a_job_hidden_by_the_rule_when_none_is_visible():
    hidden = _known("h", hidden=True, restorable=True)
    other = _known("o", hidden=True, restorable=True)
    admin = _known("a", hidden=True)
    visible, second = _known("v"), _known("w")
    assert _match(hidden) == hidden
    assert _match(admin, hidden) == hidden
    assert _match(hidden, visible) == visible
    assert _match(hidden, visible, second) is None
    assert _match(hidden, other) is None
    assert _match(admin) is None


def test_api_readers_skip_the_detail_of_a_job_hidden_by_the_rule(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 0)
    saved = {job_pages.link_key(URL): [_known("h", hidden=True, restorable=True)]}
    source = {"saved_jobs": saved, "saved_jobs_day": TODAY}
    assert job_pages.api_detail_reads([{"apply_url": URL}], source) == ([], [])


def test_the_html_page_plan_treats_a_hidden_job_as_saved(on):
    saved = {job_pages.link_key(URL): [job_pages.saved_job("h", None, hidden=True,
                                                           description_blank=True)]}
    plan = job_pages.choose_pages([{"title": TITLE, "apply_url": URL}], {0: "thin_vacancy"},
                                  saved, today=TODAY, run_number=0)
    assert (plan.open, plan.saved, plan.listing_only, plan.unconfirmed) == (set(), {0}, {0}, set())


def _plan(*jobs, known_cap=None, extra=None, run_number=0):
    saved = {job_pages.link_key(URL): list(jobs)}
    rows = [{"title": TITLE, "apply_url": URL}]
    for url, job in (extra or {}).items():
        saved[job_pages.link_key(url)] = [job]
        rows.append({"title": TITLE, "apply_url": url})
    return job_pages.choose_pages(rows, dict.fromkeys(range(len(rows)), "admitted"), saved,
                                  today=TODAY, run_number=run_number, known_cap=known_cap)


def _marked(days, job_id="h", hidden=True, rule_hidden=True, **fields):
    return job_pages.saved_job(job_id, TODAY + timedelta(days=days), hidden=hidden,
                               rule_hidden=rule_hidden, **fields)


@pytest.mark.parametrize("days, opened", [(-3, True), (0, True), (3, True), (-4, False),
                                          (4, False)])
def test_the_html_page_plan_reopens_a_rule_hidden_job_near_its_deadline(days, opened):
    plan = _plan(_marked(days))
    assert (plan.open == {0}, plan.saved) == (opened, {0})


def test_the_html_page_plan_reopens_rule_hidden_jobs_for_nothing_else(monkeypatch):
    monkeypatch.setattr(job_pages, "rotation_bucket", lambda job_id: 0)
    assert _plan(_marked(30, description_blank=True)).open == set()
    assert _plan(_marked(30)).open == set()
    assert _plan(_marked(-10, hidden=True, rule_hidden=False)).open == set()
    assert _plan(job_pages.saved_job("a", TODAY, hidden=True)).open == set()
    assert _plan(job_pages.saved_job("a", TODAY - timedelta(days=10), hidden=True)).open == set()
    monkeypatch.setattr(job_pages, "rotation_bucket", lambda job_id: -1)
    assert _plan(_marked(0), job_pages.saved_job("v", None, hidden=False)).open == set()


@pytest.mark.parametrize("in_turn", [True, False])
def test_a_rule_hidden_job_with_a_passed_deadline_reopens_on_its_turn(monkeypatch, in_turn):
    monkeypatch.setattr(job_pages, "rotation_bucket", lambda job_id: 0 if in_turn else 1)
    plan = _plan(_marked(-10))
    assert (plan.open, plan.listing_only) == (({0}, set()) if in_turn else (set(), {0}))


def test_rule_hidden_jobs_on_their_turn_come_after_visible_rotation():
    rule_first = next(f"a{n}" for n in range(500) if job_pages.rotation_bucket(f"a{n}") == 0)
    visible = next(f"v{n}" for n in range(500)
                   if job_pages.rotation_bucket(f"v{n}") == 0 and job_pages.link_key(URL + "0")
                   > job_pages.link_key(URL))
    saved = {job_pages.link_key(URL): [_marked(-10, rule_first)],
             job_pages.link_key(URL + "0"): [
                 job_pages.saved_job(visible, None, hidden=False)]}
    rows = [{"title": TITLE, "apply_url": URL}, {"title": TITLE, "apply_url": URL + "0"}]
    plan = job_pages.choose_pages(rows, {0: "admitted", 1: "admitted"}, saved, today=TODAY,
                                  run_number=0, known_cap=1)
    assert plan.open == {1}


def test_visible_jobs_come_before_rule_hidden_ones_under_the_cap():
    visible = job_pages.saved_job("v", TODAY, hidden=False)
    assert _plan(_marked(0), known_cap=1, extra={URL + "0": visible}).open == {1}


class _ReaderCursor(Cursor):
    def fetchall(self):
        if "has_posted_on" in self._last:
            return [("h", URL, TITLE, None, WHEN, True, False, 900),
                    ("a", URL + "0", TITLE, None, WHEN, True, False, 900)]
        return [("h",)] if job_check_mode.HIDDEN_REASON in self._last else []

    def fetchone(self):
        return (3, TODAY)


def _reader_jobs(cursor):
    api = SimpleAPICrawler("")
    api._get_db_conn = lambda: Conn(cursor)
    saved, _turn, _day = api._saved_jobs_for_reader("src-1")
    return saved


def test_the_api_crawler_marks_jobs_hidden_by_the_rule(on):
    saved = _reader_jobs(_ReaderCursor())
    assert job_pages.saved_listing_match(saved, URL).id == "h"
    assert job_pages.saved_listing_match(saved, URL + "0") is None


def test_off_and_report_leave_the_api_readers_saved_jobs_as_today(off):
    cursor = _ReaderCursor()
    saved = _reader_jobs(cursor)
    assert len(cursor.statements) == 3
    assert job_pages.saved_listing_match(saved, URL) is None


# --- Through each crawler to the run handle ---------------------------------------------------


def _through(crawler, source, rows, monkeypatch):
    cursor = Cursor(rows)
    monkeypatch.setattr(SimpleCrawler, "_get_db_conn", lambda self: Conn(cursor))
    for name in ("extraction_logger", "html_storage", "quality_scorer"):
        if hasattr(crawler, name):
            setattr(crawler, name, None)
    monkeypatch.setattr("crawler_v2.api_crawler.log_admission_rejections", lambda *a: None)
    monkeypatch.setattr("crawler_v2.rss_crawler.log_admission_rejections", lambda *a: None)
    monkeypatch.setattr(simple_crawler_module, "log_new_rejects", lambda *a: None)
    run = RunHandle("run-1", "src-1")
    result = asyncio.run(crawler.crawl_source({"id": "src-1", "org_name": "Ex", **source}, run))
    return run, result, cursor


def _serving(body):
    async def fetch(url, *args, **kwargs):
        return Response(200, body)
    return fetch


def _rss():
    due = (datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat()
    return ("<?xml version='1.0'?><rss version='2.0'><channel><title>Jobs</title><item>"
            f"<title>{TITLE}</title><link>{URL}</link>"
            f"<description>Location: Nairobi, Kenya. Deadline: {due}.</description>"
            "</item></channel></rss>")


def test_an_rss_crawl_puts_a_hidden_job_in_not_open(on, monkeypatch):
    crawler = SimpleRSSCrawler("")
    crawler.fetch_feed_response = _serving(_rss())
    run, result, _cursor = _through(crawler, {"careers_url": "https://example.org/feed"},
                                    [_hidden()], monkeypatch)
    assert result["status"] in ("ok", "warn")
    assert (run.not_open, run.matched_active(), run.created) == ({"hidden-1"}, 0, set())


def test_an_api_crawl_puts_a_hidden_job_in_not_open(on, monkeypatch):
    crawler = SimpleAPICrawler("")
    crawler.fetch_api_response = _serving(json.dumps(
        {"jobs": [{"title": TITLE, "url": URL, "location": "Nairobi, Kenya"}]}))
    run, result, _cursor = _through(crawler, {"careers_url": "https://example.org/api/jobs"},
                                    [_hidden()], monkeypatch)
    assert result["status"] == "ok"
    assert (run.not_open, run.matched_active(), run.created) == ({"hidden-1"}, 0, set())


def test_an_oracle_crawl_observes_a_hidden_job_without_its_detail(on, monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 0)
    saved = oracle_tests._saved(("1", {"title": TITLE, "hidden": True, "restorable": True}))
    crawler, fetch = oracle_tests._api_crawler(
        saved, {}, [oracle_tests._row("1", title="Listed title", location="")])
    run, result, _cursor = _through(crawler, {"careers_url": oracle_tests._AGRA},
                                    [_hidden(url=oracle_tests._apply("1"))], monkeypatch)
    assert not any("recruitingCEJobRequisitionDetails" in url for url in fetch.urls)
    assert result["counts"]["observed"] == 1
    assert (run.not_open, run.matched_active()) == ({"hidden-1"}, 0)


def test_an_html_crawl_observes_a_hidden_job_without_opening_its_page(on, monkeypatch):
    crawler = SimpleCrawler("")
    opened = []

    async def fetch_page(url):
        return 200, "<html><body>listing</body></html>", ""

    async def listing(html, url):
        return [{"title": TITLE, "apply_url": URL}], {
            "pages": 1, "expected": 1, "complete": True, "stop": "end"}

    async def detail(job, base_url):
        opened.append(job["apply_url"])
        return job

    crawler._fetch_page = fetch_page
    crawler._listing_jobs = listing
    crawler.enrich_job_from_detail_page = detail
    crawler._previous_listing_ids_hash = lambda source_id: None
    crawler._saved_jobs_for_pages = lambda source_id, token: (
        {job_pages.link_key(URL): [job_pages.saved_job("hidden-1", None, hidden=True)]},
        1, TODAY)
    run, result, _cursor = _through(crawler, {"careers_url": "https://example.org/careers"},
                                    [_hidden()], monkeypatch)
    assert opened == []
    assert result["counts"]["observed"] == 1
    assert (run.not_open, run.matched_active()) == ({"hidden-1"}, 0)


# --- The retired script -----------------------------------------------------------------------


def test_the_whole_source_unsuppress_script_is_retired():
    name = "unsuppress_d7_unread"
    assert not (BACKEND / "scripts" / f"{name}.py").exists()
    workflow = (BACKEND.parents[1] / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert name not in workflow
