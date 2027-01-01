"""W-52 and W-53 against real PostgreSQL: the source lifecycle rules, their locks, and the
two migrations on sources.

Runs where tests/test_crawl_ownership.py runs, in the same pytest process and with the same
guards, imported from it: only a local database whose name ends in _test, no production
variable, Python sockets to loopback only, and every psycopg2 connection checked. In CI the routes
connect as aidjobs_app with only the grants in infra/roles/02_grants.sql, as in production; the
migrations run as postgres, as the user runs them in Supabase's SQL editor.
"""
import asyncio
import threading
import time
import uuid
from pathlib import Path

import psycopg2
import psycopg2.errors
import psycopg2.extensions
import pytest
from fastapi import HTTPException

from contracts.run_ownership import SOURCE_DELETED_MESSAGE, SOURCE_LIVE_SQL, SourceDeleted

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    ADMIN_URL,
    TEST_URL,
    _add_source,
    _crawler,
    _orch,
    _sql,
    db,
    schema,
)
from tests.test_crawl_ownership import _job as _candidate

MIGRATIONS = Path(__file__).resolve().parents[3] / "infra" / "migrations"
class Rule:
    """One migration on sources: the column it limits, and values to test it with."""

    def __init__(self, stem, column, constraint, allowed, refused, broken, other_rule, default,
                 definition):
        self.migration = (MIGRATIONS / f"{stem}.sql").read_text(encoding="utf-8")
        self.rollback = (MIGRATIONS / f"{stem}_rollback.sql").read_text(encoding="utf-8")
        self.column, self.constraint = column, constraint
        self.allowed, self.refused, self.broken = allowed, refused, broken
        self.other_rule, self.default, self.definition = other_rule, default, definition


RULES = {
    "status (W-52)": Rule(
        "w52_sources_status_check", "status", "sources_status_allowed",
        allowed=("active", "paused", "deleted", "pending_validation"),
        refused=("Deleted", "paused ", " active", "ACTIVE", "", "archived"),
        broken=("Deleted", "paused ", None),
        other_rule="CHECK (status IN ('active', 'paused'))",
        default="pending_validation",
        definition="CHECK ((status = ANY (ARRAY['active'::text, 'paused'::text, "
                   "'deleted'::text, 'pending_validation'::text])))"),
    "type (W-53)": Rule(
        "w53_sources_type_check", "source_type", "sources_type_allowed",
        allowed=("html", "rss", "api"),
        refused=("json", "HTML", " html", "rss ", "", "xml", "browser"),
        broken=("json", "HTML", None),
        other_rule="CHECK (source_type IN ('html'))",
        default="html",
        definition="CHECK ((source_type = ANY (ARRAY['html'::text, 'rss'::text, "
                   "'api'::text])))"),
}


@pytest.fixture
def routes(db, monkeypatch):  # noqa: F811
    """The sources and job routes, connected to the test database as the code's own login."""
    from app import job_management, sources

    params = psycopg2.extensions.parse_dsn(TEST_URL)
    monkeypatch.setattr(sources, "_connection_params", lambda: dict(params))
    monkeypatch.setattr(job_management.db_config, "get_connection_params", lambda: dict(params))
    return sources, job_management


def _add_job(source_id, *, deleted=False):
    job_id = str(uuid.uuid4())
    _sql(
        """
        INSERT INTO jobs (id, source_id, title, canonical_hash, status, deleted_at)
        VALUES (%s, %s, 'Programme Officer', %s, 'active',
                CASE WHEN %s THEN NOW() ELSE NULL END)
        """,
        (job_id, source_id, f"hash-{job_id}", deleted),
    )
    return job_id


def _row(table, row_id):
    found = _sql(f"SELECT row_to_json(t)::text FROM {table} t WHERE id = %s", (row_id,))
    return found[0][0] if found else None


def _job(job_id):
    source_id, deleted_at = _sql("SELECT source_id, deleted_at FROM jobs WHERE id = %s",
                                 (job_id,))[0]
    return {"source_id": source_id and str(source_id), "deleted": deleted_at is not None}


def _restore(job_management, job_ids):
    request = job_management.RestoreRequest(job_ids=job_ids)
    return asyncio.run(job_management.restore_jobs(request, admin="test-admin"))["data"]


def _held(statement, params=()):
    """An open transaction on its own connection that has run `statement`; commit or roll back."""
    conn = psycopg2.connect(ADMIN_URL)
    cur = conn.cursor()
    cur.execute(statement, params)
    return conn


def _in_thread(call):
    outcome = {}

    def run():
        try:
            outcome["value"] = call()
        except BaseException as exc:  # noqa: BLE001 - reported to the test
            outcome["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, outcome


def _waits(thread, query_text, seconds=5.0):
    """True once the thread's statement containing `query_text` is waiting on a lock in
    PostgreSQL, and the thread has not finished; False when it finishes or never waits."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and thread.is_alive():
        waiting = _sql(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE wait_event_type = 'Lock' AND position(%s in query) > 0",
            (query_text,),
        )[0][0]
        if waiting:
            return thread.is_alive()
        time.sleep(0.05)
    return False


# The routes --------------------------------------------------------------------------------

def test_a_permanent_delete_with_a_live_job_changes_nothing(routes):
    sources, _jm = routes
    source = _add_source("Gone", status="deleted")
    live, hidden = _add_job(source["id"]), _add_job(source["id"], deleted=True)
    before = [_row("sources", source["id"]), _row("jobs", live), _row("jobs", hidden)]
    with pytest.raises(HTTPException) as refused:
        sources.permanently_delete_source(None, source["id"], admin="test-admin")
    assert refused.value.status_code == 409
    assert [_row("sources", source["id"]), _row("jobs", live), _row("jobs", hidden)] == before


def test_a_permanent_delete_of_a_source_whose_jobs_are_all_deleted(routes):
    sources, _jm = routes
    source = _add_source("Gone", status="deleted")
    hidden = _add_job(source["id"], deleted=True)
    _sql("INSERT INTO crawl_logs (source_id, status) VALUES (%s, 'ok')", (source["id"],))
    answer = sources.permanently_delete_source(None, source["id"], admin="test-admin")
    assert answer["status"] == "ok"
    assert _row("sources", source["id"]) is None
    assert _sql("SELECT count(*) FROM crawl_logs WHERE source_id = %s", (source["id"],))[0][0] == 0
    # Production's ON DELETE SET NULL: the deleted job stays, deleted, without its source.
    assert _job(hidden) == {"source_id": None, "deleted": True}


def test_the_source_lock_holds_back_a_new_job_for_it(routes):
    source = _add_source("Locked", status="deleted")
    holder = _held("SELECT 1 FROM sources WHERE id = %s FOR UPDATE", (source["id"],))
    try:
        conn = psycopg2.connect(TEST_URL)
        try:
            with conn.cursor() as cur:
                cur.execute("SET lock_timeout = '1s'")
                with pytest.raises(psycopg2.errors.LockNotAvailable):
                    cur.execute(
                        "INSERT INTO jobs (source_id, title, canonical_hash) "
                        "VALUES (%s, 'New', 'hash-new')", (source["id"],))
        finally:
            conn.rollback()
            conn.close()
    finally:
        holder.rollback()
        holder.close()


def test_a_restore_waits_for_a_permanent_delete_and_brings_nothing_back(routes):
    _sources, jm = routes
    source = _add_source("Gone")
    hidden = _add_job(source["id"], deleted=True)
    holder = _held("SELECT 1 FROM sources WHERE id = %s FOR UPDATE", (source["id"],))
    thread, outcome = _in_thread(lambda: _restore(jm, [hidden]))
    try:
        assert _waits(thread, "FOR SHARE OF s"), "the restore did not wait for its source"
        holder.cursor().execute("DELETE FROM sources WHERE id = %s", (source["id"],))
        holder.commit()
    finally:
        holder.close()
    thread.join(10)
    assert "error" not in outcome, outcome.get("error")
    assert outcome["value"]["restored_count"] == 0
    assert _job(hidden) == {"source_id": None, "deleted": True}


def test_a_restore_waits_for_a_source_delete_and_brings_nothing_back(routes):
    _sources, jm = routes
    source = _add_source("Going")
    hidden = _add_job(source["id"], deleted=True)
    holder = _held("UPDATE sources SET status = 'deleted' WHERE id = %s", (source["id"],))
    thread, outcome = _in_thread(lambda: _restore(jm, [hidden]))
    try:
        assert _waits(thread, "FOR SHARE OF s"), "the restore did not wait for the delete"
        holder.commit()
    finally:
        holder.close()
    thread.join(10)
    assert "error" not in outcome, outcome.get("error")
    assert outcome["value"]["restored_count"] == 0
    assert outcome["value"]["not_restored_count"] == 1
    assert _job(hidden) == {"source_id": source["id"], "deleted": True}


def test_a_restore_brings_back_jobs_of_a_live_source_only(routes):
    _sources, jm = routes
    live_source, gone_source = _add_source("Live"), _add_source("Gone", status="deleted")
    paused_source = _add_source("Paused", status="paused")
    back = _add_job(live_source["id"], deleted=True)
    also_back = _add_job(paused_source["id"], deleted=True)
    kept = _add_job(gone_source["id"], deleted=True)
    data = _restore(jm, [back, also_back, kept])
    assert sorted(data["restored_ids"]) == sorted([back, also_back])
    assert data["not_restored_count"] == 1
    assert [_job(back)["deleted"], _job(also_back)["deleted"], _job(kept)["deleted"]] == [
        False, False, True]


def test_an_edit_of_a_deleted_source_changes_nothing(routes):
    sources, _jm = routes
    source = _add_source("Gone", status="deleted")
    before = _row("sources", source["id"])
    with pytest.raises(HTTPException) as refused:
        sources.update_source(None, source["id"], sources.SourceUpdate(status="active"),
                              admin="test-admin")
    assert refused.value.status_code == 409
    assert _row("sources", source["id"]) == before


def test_a_permanent_delete_waits_for_a_new_job_of_its_source_and_then_refuses(routes):
    sources, _jm = routes
    source = _add_source("Gone", status="deleted")
    holder = psycopg2.connect(ADMIN_URL)
    cur = holder.cursor()
    cur.execute("INSERT INTO jobs (source_id, title, canonical_hash) "
                "VALUES (%s, 'New', 'hash-new') RETURNING id", (source["id"],))
    job_id = str(cur.fetchone()[0])
    thread, outcome = _in_thread(
        lambda: sources.permanently_delete_source(None, source["id"], admin="test-admin"))
    try:
        assert _waits(thread, "id::text, status"), "the delete did not wait for the new job"
        holder.commit()
    finally:
        holder.close()
    thread.join(10)
    assert isinstance(outcome.get("error"), HTTPException), outcome
    assert outcome["error"].status_code == 409
    assert _row("sources", source["id"]) is not None
    assert _job(job_id) == {"source_id": source["id"], "deleted": False}


def test_a_permanent_delete_while_a_run_is_running_changes_nothing(routes):
    sources, _jm = routes
    source = _add_source("Gone", status="deleted")
    hidden = _add_job(source["id"], deleted=True)
    _sql("INSERT INTO crawl_logs (source_id, status) VALUES (%s, 'running')", (source["id"],))
    before = [_row("sources", source["id"]), _row("jobs", hidden),
              _sql("SELECT count(*) FROM crawl_logs WHERE source_id = %s", (source["id"],))]
    with pytest.raises(HTTPException) as refused:
        sources.permanently_delete_source(None, source["id"], admin="test-admin")
    assert refused.value.status_code == 409
    assert [_row("sources", source["id"]), _row("jobs", hidden),
            _sql("SELECT count(*) FROM crawl_logs WHERE source_id = %s",
                 (source["id"],))] == before


def test_a_restore_of_a_job_whose_source_was_deleted_permanently(routes):
    sources, jm = routes
    source = _add_source("Gone", status="deleted")
    hidden = _add_job(source["id"], deleted=True)
    sources.permanently_delete_source(None, source["id"], admin="test-admin")
    data = _restore(jm, [hidden])
    assert (data["restored_count"], data["not_restored_count"]) == (0, 1)
    assert data["message"] == ("Restored 0 jobs. 1 job cannot be restored: the source was "
                               "deleted permanently.")
    assert _job(hidden) == {"source_id": None, "deleted": True}


def test_a_restore_under_a_source_without_a_status_goes_through(routes):
    """Only a database without W-52's rule (a development copy) can hold such a source."""
    _sources, jm = routes
    _sql(RULES["status (W-52)"].rollback)
    try:
        source = _add_source("Old")
        _sql("UPDATE sources SET status = NULL WHERE id = %s", (source["id"],))
        hidden = _add_job(source["id"], deleted=True)
        assert _restore(jm, [hidden])["restored_count"] == 1
    finally:
        _as_production()


# A crawl and a source delete ---------------------------------------------------------------

def test_a_crawl_saves_nothing_once_its_source_is_deleted_and_is_not_counted(routes):
    sources, _jm = routes
    source = _add_source("Example", failures=4)
    orch = _orch()
    run_id, started = orch._begin(source["id"], False)
    assert started
    sources.delete_source(None, source["id"], admin="test-admin")
    with pytest.raises(SourceDeleted, match=SOURCE_DELETED_MESSAGE):
        _crawler().save_jobs([_candidate(1)], source["id"], "Example", run_token=run_id)
    assert _sql("SELECT count(*) FROM jobs WHERE source_id = %s", (source["id"],))[0][0] == 0
    failed = {"status": "failed", "message": SOURCE_DELETED_MESSAGE, "counts": {}}
    assert orch._finish(source["id"], run_id, failed, mode="normal", health=None) is True
    assert _sql("SELECT status, consecutive_failures, last_crawl_status FROM sources "
                "WHERE id = %s", (source["id"],))[0] == ("deleted", 4, "failed")
    assert _sql("SELECT status FROM crawl_logs WHERE id = %s", (run_id,))[0][0] == "failed"


def test_a_source_delete_gives_up_on_a_long_save_and_changes_nothing(routes, monkeypatch):
    sources, _jm = routes
    monkeypatch.setattr(sources, "DELETE_LOCK_TIMEOUT", "1s")
    source = _add_source("Example")
    live = _add_job(source["id"])
    before = [_row("sources", source["id"]), _row("jobs", live)]
    holder = psycopg2.connect(TEST_URL)
    holder.cursor().execute(SOURCE_LIVE_SQL, (source["id"],))
    try:
        delete, outcome = _in_thread(
            lambda: sources.delete_source(None, source["id"], admin="test-admin"))
        delete.join(10)
        assert not delete.is_alive(), "the source delete did not give up on the save"
    finally:
        holder.rollback()
        holder.close()
    assert isinstance(outcome.get("error"), HTTPException), outcome
    assert outcome["error"].status_code == 409
    assert [_row("sources", source["id"]), _row("jobs", live)] == before


def test_a_permanent_delete_goes_ahead_while_another_source_is_crawled(routes):
    sources, _jm = routes
    other = _add_source("Other")
    _sql("INSERT INTO crawl_logs (source_id, status) VALUES (%s, 'running')", (other["id"],))
    source = _add_source("Gone", status="deleted")
    _add_job(source["id"], deleted=True)
    answer = sources.permanently_delete_source(None, source["id"], admin="test-admin")
    assert answer["status"] == "ok" and _row("sources", source["id"]) is None


def test_a_finish_is_not_held_back_by_a_waiting_save_and_a_queued_source_delete(routes):
    """The finish holds the run row; the save holds the source FOR KEY SHARE and waits for the
    run row; the source delete queues FOR UPDATE behind the save. The finish's FOR NO KEY UPDATE
    on the source must still be granted at once, or the three would deadlock."""
    from contracts.run_ownership import OwnershipLost

    sources, _jm = routes
    source = _add_source("Example")
    run_id, _started = _orch()._begin(source["id"], False)
    finisher = _held("UPDATE crawl_logs SET message = 'finishing' WHERE id = %s", (run_id,))
    save, saved = _in_thread(lambda: _crawler().save_jobs(
        [_candidate(1)], source["id"], "Example", run_token=run_id))
    delete = None
    try:
        assert _waits(save, "FROM crawl_logs"), "the save did not wait for the run row"
        delete, deleted = _in_thread(
            lambda: sources.delete_source(None, source["id"], admin="test-admin"))
        assert _waits(delete, "id::text, org_name"), "the source delete did not wait for the save"
        cur = finisher.cursor()
        cur.execute("SET LOCAL lock_timeout = '3s'")
        _orch()._update_source(
            cur,
            source["id"],
            outcome="success",
            run_status="ok",
            message="Found 1 jobs",
            counts={"found": 1, "inserted": 0, "updated": 0},
            health=None,
        )
        cur.execute("UPDATE crawl_logs SET status = 'ok' WHERE id = %s", (run_id,))
        finisher.commit()
    finally:
        finisher.close()
    save.join(30)
    delete.join(30)
    assert isinstance(saved.get("error"), OwnershipLost), saved
    assert "error" not in deleted, deleted.get("error")
    assert _sql("SELECT count(*) FROM jobs WHERE source_id = %s AND deleted_at IS NULL",
                (source["id"],))[0][0] == 0
    assert _sql("SELECT status FROM sources WHERE id = %s", (source["id"],))[0][0] == "deleted"


def test_a_save_waits_for_a_source_delete_in_progress_and_saves_nothing(routes):
    source = _add_source("Example")
    run_id, _started = _orch()._begin(source["id"], False)
    holder = _held("SELECT 1 FROM sources WHERE id = %s FOR UPDATE", (source["id"],))
    holder.cursor().execute("UPDATE sources SET status = 'deleted' WHERE id = %s",
                            (source["id"],))
    thread, outcome = _in_thread(
        lambda: _crawler().save_jobs([_candidate(1)], source["id"], "Example", run_token=run_id))
    try:
        assert _waits(thread, "FOR KEY SHARE"), "the save did not wait for the source delete"
        holder.commit()
    finally:
        holder.close()
    thread.join(30)
    assert isinstance(outcome.get("error"), SourceDeleted), outcome
    assert _sql("SELECT count(*) FROM jobs WHERE source_id = %s", (source["id"],))[0][0] == 0


def test_a_source_delete_waits_for_a_save_in_progress_and_hides_its_jobs(routes):
    sources, _jm = routes
    source = _add_source("Example")
    holder = psycopg2.connect(TEST_URL)
    cur = holder.cursor()
    cur.execute(SOURCE_LIVE_SQL, (source["id"],))
    cur.execute("INSERT INTO jobs (source_id, title, canonical_hash) "
                "VALUES (%s, 'Saved', 'hash-saved') RETURNING id", (source["id"],))
    job_id = str(cur.fetchone()[0])
    thread, outcome = _in_thread(
        lambda: sources.delete_source(None, source["id"], admin="test-admin"))
    try:
        assert _waits(thread, "id::text, org_name"), "the delete did not wait for the save"
        holder.commit()
    finally:
        holder.close()
    thread.join(10)
    assert "error" not in outcome, outcome.get("error")
    assert _job(job_id) == {"source_id": source["id"], "deleted": True}


def test_a_save_lock_does_not_hold_back_a_finish_or_a_takeover(routes):
    source = _add_source("Example")
    holder = psycopg2.connect(TEST_URL)
    holder.cursor().execute(SOURCE_LIVE_SQL, (source["id"],))
    try:
        conn = psycopg2.connect(ADMIN_URL)
        try:
            with conn.cursor() as cur:
                cur.execute("SET lock_timeout = '1s'")
                _orch()._update_source(cur, source["id"], outcome="fail", run_status="fail",
                                       message="Timed out", counts={}, health=None)
        finally:
            conn.rollback()
            conn.close()
    finally:
        holder.rollback()
        holder.close()


@pytest.mark.parametrize("start, to", [("active", "paused"), ("paused", "active")])
def test_an_edit_pauses_and_resumes(routes, start, to):
    sources, _jm = routes
    source = _add_source("Example", status=start)
    sources.update_source(None, source["id"], sources.SourceUpdate(status=to), admin="test-admin")
    status, lasting = _sql(
        "SELECT status, lasting_pause FROM sources WHERE id = %s", (source["id"],))[0]
    assert status == to
    assert lasting is (to == "paused")


def test_an_edit_cannot_activate_a_pending_source(routes):
    """W-40: only the Activate action leaves pending_validation."""
    sources, _jm = routes
    source = _add_source("Example", status="pending_validation")
    with pytest.raises(Exception) as refused:
        sources.update_source(None, source["id"], sources.SourceUpdate(status="active"),
                              admin="test-admin")
    assert getattr(refused.value, "status_code", None) == 409
    rows = _sql("SELECT status FROM sources WHERE id = %s", (source["id"],))
    assert rows[0][0] == "pending_validation"


# The weekly paused retry (T2-06, Q-2) ------------------------------------------------------

def _states():
    return {
        row[0]: row[1:]
        for row in _sql("SELECT id::text, status, consecutive_failures, last_crawl_message "
                        "FROM sources")
    }


def test_the_weekly_paused_retry_activates_an_old_paused_source_and_one_failure_pauses_it(
    db,  # noqa: F811
):
    """Against uuid ids, as in production: the retry's UPDATE must not fail on uuid = text."""
    old = _add_source("Old Paused", status="paused", failures=5)
    recent = _add_source("Recent Paused", status="paused", failures=5)
    active = _add_source("Active", failures=2)
    _sql("UPDATE sources SET updated_at = NOW() - interval '8 days' WHERE id IN (%s, %s)",
         (old["id"], active["id"]))
    orch = _orch()
    summary = orch._paused_retry_once()
    assert (summary["retried"], summary["org_names"]) == (1, ["Old Paused"])
    states = _states()
    assert states[old["id"]] == ("active", 4, "weekly paused retry")
    assert states[recent["id"]] == ("paused", 5, None)
    assert states[active["id"]] == ("active", 2, None)
    assert orch._paused_retry_once() is None

    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor() as cur:
            orch._update_source(cur, old["id"], outcome="fail", run_status="fail",
                                message="HTTP 404", counts={}, health=None,
                                failure_class="source")
        conn.commit()
    finally:
        conn.close()
    status, failures, message = _states()[old["id"]]
    assert (status, failures) == ("paused", 5)
    assert message.endswith("(auto-paused after 5 failures)")


def test_lasting_pause_is_not_retried_after_seven_days(routes):
    sources, _jm = routes
    held = _add_source("Held", status="active")
    sources.update_source(None, held["id"], sources.SourceUpdate(status="paused"),
                          admin="test-admin")
    auto = _add_source("Auto Paused", status="paused", failures=5)
    icims = _add_source("iCIMS Like", status="paused", failures=5)
    _sql("UPDATE sources SET last_crawl_message = %s WHERE id = %s",
         ("DNS lookup failed", icims["id"]))
    _sql("UPDATE sources SET updated_at = NOW() - interval '8 days' WHERE id IN (%s, %s, %s)",
         (held["id"], auto["id"], icims["id"]))
    summary = _orch()._paused_retry_once()
    assert summary["retried"] == 2
    assert set(summary["org_names"]) == {"Auto Paused", "iCIMS Like"}
    held_row = _sql("SELECT status, lasting_pause FROM sources WHERE id = %s", (held["id"],))[0]
    assert held_row == ("paused", True)
    assert _sql("SELECT status FROM sources WHERE id = %s", (auto["id"],))[0][0] == "active"
    assert _sql("SELECT status FROM sources WHERE id = %s", (icims["id"],))[0][0] == "active"


def test_lasting_pause_of_an_already_auto_paused_source_does_not_set_it_active(routes):
    sources, _jm = routes
    source = _add_source("Auto", status="paused", failures=5)
    sources.update_source(None, source["id"], sources.SourceUpdate(lasting_pause=True),
                          admin="test-admin")
    status, lasting = _sql(
        "SELECT status, lasting_pause FROM sources WHERE id = %s", (source["id"],))[0]
    assert (status, lasting) == ("paused", True)


def test_resume_of_a_lasting_pause_clears_the_flag_and_leaves_next_run_at(routes):
    sources, _jm = routes
    source = _add_source("Held", status="active")
    sources.update_source(None, source["id"], sources.SourceUpdate(status="paused"),
                          admin="test-admin")
    before = _sql("SELECT next_run_at, consecutive_failures FROM sources WHERE id = %s",
                  (source["id"],))[0]
    sources.update_source(None, source["id"], sources.SourceUpdate(status="active"),
                          admin="test-admin")
    status, lasting, nxt, failures = _sql(
        "SELECT status, lasting_pause, next_run_at, consecutive_failures FROM sources "
        "WHERE id = %s", (source["id"],))[0]
    assert (status, lasting) == ("active", False)
    assert nxt == before[0] and failures == before[1]


def test_list_and_get_return_lasting_pause_and_a_missing_column_is_false(routes, monkeypatch):
    sources, _jm = routes
    source = _add_source("Held", status="paused")
    _sql("UPDATE sources SET lasting_pause = TRUE WHERE id = %s", (source["id"],))
    got = sources.get_source(source["id"], admin="test-admin")
    assert got["data"]["lasting_pause"] is True
    listed = sources.list_sources(None, admin="test-admin")
    item = next(row for row in listed["data"]["items"] if row["id"] == source["id"])
    assert item["lasting_pause"] is True
    from tests.test_crawl_ownership import LP_ROLLBACK, LP_MIGRATION
    _sql(LP_ROLLBACK.read_text(encoding="utf-8"))
    try:
        missing = sources.get_source(source["id"], admin="test-admin")
        assert missing["data"]["lasting_pause"] is False
        listed = sources.list_sources(None, admin="test-admin")
        item = next(row for row in listed["data"]["items"] if row["id"] == source["id"])
        assert item["lasting_pause"] is False
        _sql("UPDATE sources SET updated_at = NOW() - interval '8 days' WHERE id = %s",
             (source["id"],))
        summary = _orch()._paused_retry_once()
        assert summary["retried"] == 1
        assert _sql("SELECT status FROM sources WHERE id = %s", (source["id"],))[0][0] == "active"
    finally:
        from tests.test_crawl_ownership import _migrate_runner, ADMIN_URL
        _migrate_runner()._run_psql_file(ADMIN_URL, LP_MIGRATION)


# The health score (C-2: ids compared as uuid) ----------------------------------------------

def _add_health_rows(source_id, *, apply_urls, status="active"):
    for apply_url in apply_urls:
        job_id = str(uuid.uuid4())
        _sql(
            """
            INSERT INTO jobs (id, source_id, title, canonical_hash, status, apply_url)
            VALUES (%s, %s, 'Programme Officer', %s, %s, %s)
            """,
            (job_id, source_id, f"hash-{job_id}", status, apply_url),
        )


def _add_run(source_id, status, *, days_ago=1, found=10, inserted=2, updated=1, run_kind=None):
    _sql(
        """
        INSERT INTO crawl_logs (source_id, ran_at, status, found, inserted, updated, run_kind)
        VALUES (%s, NOW() - make_interval(days => %s), %s, %s, %s, %s, %s)
        """,
        (source_id, days_ago, status, found, inserted, updated, run_kind),
    )


def test_the_health_score_reads_only_its_sources_rows_by_uuid(db):  # noqa: F811
    from app.source_health import SourceHealthScorer

    source = _add_source("Scored")
    other = _add_source("Other")
    _add_health_rows(source["id"], apply_urls=[None, "https://scored.example.org/apply/1",
                                               "https://scored.example.org/apply/2",
                                               "https://scored.example.org/apply/3"])
    _add_health_rows(source["id"], apply_urls=[None], status="expired")
    _add_health_rows(other["id"], apply_urls=[None, "https://other.example.org/careers"])
    for _ in range(3):
        _add_run(source["id"], "ok")
    _add_run(source["id"], "fail", found=0, inserted=0, updated=0)
    _add_run(source["id"], "ok", run_kind="blank_desc_enrich", found=50, inserted=50)
    _add_run(source["id"], "ok", days_ago=40, found=50, inserted=50)
    for _ in range(4):
        _add_run(other["id"], "fail", found=0, inserted=0, updated=0)

    scorer = SourceHealthScorer(TEST_URL)
    health = scorer.calculate_health_score(source["id"])
    # Reliability 3 ok of 4 runs; activity 9 changes of 30 found (2.7 a crawl, 50 + 13.5);
    # quality 1 empty link of 4 active jobs; engagement is fixed at 50.
    assert health["components"] == {
        "reliability": 75.0, "activity": 63.5, "quality": 75.0, "engagement": 50.0,
    }
    assert health["score"] == 67.8
    # The admin route passes the source row; the same rows are read.
    row = _sql("SELECT org_type, consecutive_failures FROM sources WHERE id = %s",
               (source["id"],))[0]
    given = scorer.calculate_health_score(
        source["id"], {"org_type": row[0], "consecutive_failures": row[1]})
    assert given == health
    # id::text matched only the lower-case form; any other spelling still finds nothing.
    assert scorer.calculate_health_score(source["id"].upper())["score"] == 0.0
    assert scorer.calculate_health_score("not-a-uuid")["score"] == 0.0


def test_the_health_score_queries_can_use_the_id_indexes(db):  # noqa: F811
    """The uuid columns are compared bare, so the planner can use sources_pkey and
    idx_crawl_logs_source_id; id::text = %s could not."""
    from psycopg2.extras import RealDictCursor

    from app.source_health import SourceHealthScorer

    source = _add_source("Planned")
    _add_run(source["id"], "ok")
    seen = []

    class _Recording(RealDictCursor):
        def execute(self, query, vars=None):
            seen.append((query, vars))
            return super().execute(query, vars)

    real = psycopg2.connect(TEST_URL)

    class _Conn:
        def cursor(self, cursor_factory=None):
            return real.cursor(cursor_factory=_Recording)

        def close(self):
            real.close()

    scorer = SourceHealthScorer(TEST_URL)
    scorer._get_db_conn = _Conn
    scorer.calculate_health_score(source["id"])
    assert len(seen) == 4

    conn = psycopg2.connect(ADMIN_URL)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL enable_seqscan = off")
            plans = []
            for query, params in seen:
                cur.execute("EXPLAIN " + query, params)
                plans.append("\n".join(r[0] for r in cur.fetchall()))
    finally:
        conn.rollback()
        conn.close()
    sources_plan, reliability_plan, activity_plan, _quality_plan = plans
    assert "sources_pkey" in sources_plan and "(id = '" in sources_plan, sources_plan
    for plan in (reliability_plan, activity_plan):
        assert "idx_crawl_logs_source_id" in plan and "(source_id = '" in plan, plan
    assert all("(id)::text" not in p and "(source_id)::text" not in p for p in plans), plans


# The daily crawl-health mail: history and its savepoint -------------------------------------

def _add_partial_run(source_id, days_ago, *, status="warn", run_kind=None):
    _sql(
        """
        INSERT INTO crawl_logs (source_id, ran_at, status, message, found, valid_count,
                                observed, listing_complete, listing_stop, counted, run_kind)
        VALUES (%s, NOW() - make_interval(days => %s), %s, 'Found 10 jobs; listing partial',
                10, 10, 0, false, 'pager not followed', false, %s)
        """,
        (source_id, days_ago, status, run_kind),
    )


def _health_sources():
    _sql("TRUNCATE crawl_health_mail")
    old = _add_source("Old Partial", last_status="warn")
    _sql("UPDATE sources SET last_crawl_message = 'Found 10 jobs; listing partial' "
         "WHERE id = %s", (old["id"],))
    _add_partial_run(old["id"], 1)
    _add_partial_run(old["id"], 5)
    paused = _add_source("Off", status="paused", last_status="failed")
    _sql("UPDATE sources SET last_crawl_message = 'HTTP 404' WHERE id = %s", (paused["id"],))
    _add_run(paused["id"], "failed", days_ago=2)
    return old, paused


def test_the_crawl_health_history_reads_recent_finished_runs_of_the_given_sources(db):  # noqa: F811
    from psycopg2.extras import RealDictCursor

    from app import crawl_health as ch

    source = _add_source("Long")
    other = _add_source("Other")
    for days_ago in range(1, ch.HISTORY_RUNS + 4):
        _add_partial_run(source["id"], days_ago)
    _add_partial_run(source["id"], 0, status="running")
    _add_partial_run(source["id"], 0, status="ok", run_kind="blank_desc_enrich")
    _add_partial_run(other["id"], 1)
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            rows = ch.load_source_health_rows(cur)
            history = ch.load_crawl_history(cur, [r["id"] for r in rows
                                                  if r["org_name"] == "Long"])
    finally:
        conn.close()
    assert list(history) == [source["id"]]
    runs = history[source["id"]]
    # One run beyond the window gives the oldest run its previous kept count.
    assert len(runs) == ch.HISTORY_RUNS + 1
    assert {r["status"] for r in runs} == {"warn"}
    times = [r["ran_at"] for r in runs]
    assert times == sorted(times, reverse=True)
    assert runs[0]["listing_stop"] == "pager not followed"
    assert runs[0]["message"] == "Found 10 jobs; listing partial"
    long_row = next(r for r in rows if r["org_name"] == "Long")
    assert long_row["last_run_at"] == runs[0]["ran_at"]


def test_the_crawl_health_preview_works_on_a_read_only_cursor(db):  # noqa: F811
    from psycopg2.extras import RealDictCursor

    from app import crawl_health as ch

    _health_sources()
    conn = psycopg2.connect(TEST_URL)
    try:
        conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SHOW transaction_read_only")
            assert cur.fetchone()["transaction_read_only"] == "on"
            body = ch.compose_crawl_health_body(cur)
    finally:
        conn.rollback()
        conn.close()
    assert "New issues" in body
    assert "Old Partial — partial since " in body and "(2 runs)" in body
    assert "Auto-paused sources:\n  - Off — last crawl " in body and ": HTTP 404" in body
    assert "Lasting pause:\n  (none)" in body
    assert "Failed:\n  (none)" in body
    assert "Duplicate rate (org+title+place, open):" in body
    assert _sql("SELECT count(*) FROM crawl_health_mail")[0][0] == 0


def test_a_failed_history_query_keeps_the_claim_and_the_duplicate_metrics(db, monkeypatch):  # noqa: F811
    from app import crawl_health as ch

    _health_sources()
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")

    def broken(cur, source_ids):
        cur.execute("SELECT no_such_column FROM crawl_logs")

    monkeypatch.setattr(ch, "load_crawl_history", broken)
    sent = {}
    monkeypatch.setattr(ch, "send_resend", lambda **kwargs: sent.update(kwargs) or 200)
    conn = psycopg2.connect(TEST_URL)
    try:
        result = ch.run_crawl_health_once(conn)
    finally:
        conn.close()
    assert result["delivery"] == "sent"
    assert _sql("SELECT delivery, http_status FROM crawl_health_mail") == [("sent", 200)]
    body = sent["text"]
    assert "New issues" not in body and "Auto-paused sources" not in body
    assert "Failed:\n  - Off" in body
    assert "Duplicate rate (org+title+place, open):" in body
    _sql("TRUNCATE crawl_health_mail")


# The migrations ----------------------------------------------------------------------------

def _undo_all():
    for each in RULES.values():
        _sql(each.rollback)


def _as_production():
    """Both rules back, as in production since 10 November 2026 (infra/schema_baseline.sql)."""
    _sql("TRUNCATE jobs, crawl_logs, crawl_locks, sources CASCADE")
    _undo_all()
    for each in RULES.values():
        _run_file(each.migration)


@pytest.fixture(params=list(RULES), ids=list(RULES))
def rule(request, db):  # noqa: F811
    """Each test starts without either rule; production's rules are back afterwards."""
    _undo_all()
    yield RULES[request.param]
    _as_production()


def test_the_test_schema_has_productions_rules(db):  # noqa: F811
    for each in RULES.values():
        assert _state(each) == ((True, each.definition), "NO")


def _state(rule):
    constraint = _sql(
        "SELECT convalidated, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'public.sources'::regclass AND conname = %s", (rule.constraint,))
    nullable = _sql(
        "SELECT is_nullable FROM information_schema.columns WHERE table_schema = 'public' "
        "AND table_name = 'sources' AND column_name = %s", (rule.column,))[0][0]
    return (constraint[0] if constraint else None), nullable


def _set(rule, source_id, value):
    _sql(f"UPDATE sources SET {rule.column} = %s WHERE id = %s", (value, source_id))


def _value(rule, source_id):
    return _sql(f"SELECT {rule.column} FROM sources WHERE id = %s", (source_id,))[0][0]


def _run_file(text):
    """Run a migration file as the SQL editor does: one session, its own BEGIN and COMMIT."""
    conn = psycopg2.connect(ADMIN_URL)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(text)
    finally:
        conn.close()


def test_without_the_migration_any_value_is_stored(rule):
    source = _add_source("Example")
    _set(rule, source["id"], rule.broken[0])
    _set(rule, source["id"], None)
    assert _state(rule) == (None, "YES")


def test_the_migration_allows_only_its_values_and_never_none(rule):
    source = _add_source("Example")
    _run_file(rule.migration)
    assert _state(rule) == ((True, rule.definition), "NO")
    for value in rule.allowed:
        _set(rule, source["id"], value)
    for value in rule.refused:
        with pytest.raises(psycopg2.errors.CheckViolation):
            _set(rule, source["id"], value)
    with pytest.raises(psycopg2.errors.NotNullViolation):
        _set(rule, source["id"], None)
    with pytest.raises(psycopg2.errors.CheckViolation):
        _sql(f"INSERT INTO sources (careers_url, {rule.column}) VALUES (%s, %s)",
             ("https://other.example.org/jobs", rule.refused[0]))
    # A row added without a value takes production's default, which the rule allows.
    _sql("INSERT INTO sources (careers_url) VALUES ('https://default.example.org/jobs')")
    assert _sql(f"SELECT {rule.column} FROM sources WHERE careers_url = "
                "'https://default.example.org/jobs'")[0][0] == rule.default


def test_the_migration_runs_again_without_change(rule):
    _add_source("Example")
    _run_file(rule.migration)
    _run_file(rule.migration)
    assert _state(rule) == ((True, rule.definition), "NO")


@pytest.mark.parametrize("which", [0, 1, 2], ids=["first", "second", "none"])
def test_the_migration_stops_and_changes_nothing_when_a_row_breaks_the_rule(rule, which):
    bad = rule.broken[which]
    source = _add_source("Example")
    _set(rule, source["id"], bad)
    with pytest.raises(psycopg2.errors.RaiseException, match="nothing was changed"):
        _run_file(rule.migration)
    assert _state(rule) == (None, "YES")
    assert _value(rule, source["id"]) == bad


def test_the_migration_stops_when_the_name_has_another_rule(rule):
    _sql(f"ALTER TABLE sources ADD CONSTRAINT {rule.constraint} {rule.other_rule}")
    with pytest.raises(psycopg2.errors.RaiseException, match="another definition"):
        _run_file(rule.migration)
    constraint, nullable = _state(rule)
    assert constraint[1] != rule.definition and nullable == "YES"


def test_the_migration_stops_within_seconds_while_a_crawl_writes(rule):
    source = _add_source("Example")
    writer = _held("UPDATE sources SET last_crawl_status = 'ok' WHERE id = %s", (source["id"],))
    try:
        started = time.monotonic()
        with pytest.raises(psycopg2.errors.LockNotAvailable):
            _run_file(rule.migration)
        assert time.monotonic() - started < 15
    finally:
        writer.rollback()
        writer.close()
    assert _state(rule) == (None, "YES")


def test_the_rollback_undoes_the_migration_and_runs_again(rule):
    _add_source("Example")
    _run_file(rule.migration)
    _run_file(rule.rollback)
    _run_file(rule.rollback)
    assert _state(rule) == (None, "YES")
    _run_file(rule.migration)
    assert _state(rule) == ((True, rule.definition), "NO")


@pytest.mark.parametrize("order", [["status (W-52)", "type (W-53)"],
                                   ["type (W-53)", "status (W-52)"]], ids=["52-53", "53-52"])
def test_the_two_migrations_apply_in_either_order(db, order):  # noqa: F811
    _undo_all()
    try:
        _add_source("Example")
        for name in order:
            _run_file(RULES[name].migration)
        for each in RULES.values():
            assert _state(each) == ((True, each.definition), "NO")
    finally:
        _as_production()


# The connection pool (S-1) against a real server ------------------------------------------------

def _settings(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT current_setting('statement_timeout'), current_setting('work_mem'), "
                    "current_setting('default_transaction_read_only'), "
                    "current_setting('application_name')")
        return cur.fetchone()


def test_a_pooled_connection_comes_back_rolled_back_and_reset():
    """The next caller gets the same server session (one login), with the last caller's
    transaction rolled back and its session as a new login has it: settings, read-only, temporary
    table and advisory locks all gone (DISCARD ALL plus psycopg2's own settings)."""
    from app import db_connect

    pool = db_connect.ConnectionPool(reaper=False)
    connect = db_connect.wrap(psycopg2.connect, pool=pool)  # the guarded connect of this file
    lock = 531_001
    fresh = psycopg2.connect(TEST_URL)
    try:
        as_new = _settings(fresh)
    finally:
        fresh.close()
    try:
        first = connect(TEST_URL)
        assert isinstance(first, db_connect.PooledConnection)
        session = first.get_backend_pid()
        first.autocommit = True
        with first.cursor() as cur:
            cur.execute("CREATE TEMP TABLE s1_probe (x int)")
            cur.execute("SET statement_timeout = '7s'")
            cur.execute("SET work_mem = '7MB'")
            cur.execute("SET application_name = 's1-dirty'")
            cur.execute("SELECT pg_advisory_lock(%s)", (lock,))
        first.set_session(readonly=True)
        first.autocommit = False
        with first.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (lock + 1,))
        assert first.get_transaction_status() == psycopg2.extensions.TRANSACTION_STATUS_INTRANS
        first.close()
        assert first.closed == 1

        second = connect(TEST_URL)
        try:
            assert second.get_backend_pid() == session
            assert second.autocommit is False and second.readonly is None
            assert second.isolation_level is None and second.deferrable is None
            assert _settings(second) == as_new
            assert second.get_parameter_status("DateStyle").startswith("ISO")
            with second.cursor() as cur:
                cur.execute("SELECT to_regclass('pg_temp.s1_probe'), current_setting("
                            "'transaction_read_only')")
                assert cur.fetchone() == (None, "off")
                cur.execute("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                            "AND pid = pg_backend_pid()")
                assert cur.fetchone()[0] == 0
        finally:
            second.close()
        # Another session can take both locks: the transaction and the session really ended.
        other = psycopg2.connect(TEST_URL)
        try:
            with other.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_lock(%s), pg_try_advisory_lock(%s)",
                            (lock, lock + 1))
                assert cur.fetchone() == (True, True)
                cur.execute("SELECT pg_advisory_unlock_all()")
        finally:
            other.close()
        stats = pool.stats()
        assert (stats["logins"], stats["reuses"], stats["discarded"]) == (1, 1, 0)
    finally:
        pool.close_idle()


def test_a_pooled_connection_the_server_ended_is_not_lent_again():
    """The server ends an idle pooled session with a message ("terminating connection"); libpq
    keeps it as a notice and the connection still looks open. The next caller gets a new one."""
    from app import db_connect

    pool = db_connect.ConnectionPool(reaper=False)
    connect = db_connect.wrap(psycopg2.connect, pool=pool)
    try:
        first = connect(TEST_URL)
        ended = first.get_backend_pid()
        first.close()
        # Its own connection class keeps this session out of the pool.
        other = psycopg2.connect(TEST_URL, connection_factory=psycopg2.extensions.connection)
        try:
            other.autocommit = True
            with other.cursor() as cur:
                cur.execute("SELECT pg_terminate_backend(%s, 5000)", (ended,))
                assert cur.fetchone() == (True,)
        finally:
            other.close()
        time.sleep(0.2)
        second = connect(TEST_URL)
        try:
            assert second.get_backend_pid() != ended
            with second.cursor() as cur:
                cur.execute("SELECT 1")
                assert cur.fetchone() == (1,)
        finally:
            second.close()
        stats = pool.stats()
        assert (stats["logins"], stats["reuses"], stats["discarded"]) == (2, 0, 1)
    finally:
        pool.close_idle()
