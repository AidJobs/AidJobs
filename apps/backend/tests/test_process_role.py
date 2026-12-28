"""S-3: the process role (AIDJOBS_PROCESS_ROLE = all / web / crawler) and catalogue signals.

No database here: connections are fakes that record their SQL. The real tables (signal rows,
crawl requests, the crawl status read from the database) are tested in test_process_role_db.py.

Acceptance checks (tech-debt close-out plan, S-3):
1. The crawler role only writes signal rows and never imports or runs the search index, the
   catalogue pass or the facts caches, nor sends search-engine notices.
2. The web role alone runs the catalogue pass, the index drops and the revalidate hook (from the
   signal rows) and refuses to start the scheduler.
5. Role all (the default, production) behaves as before: no signal is read or written.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import psycopg2.errors
import pytest

import orchestrator
from app import catalogue_rebuild, db_connect, search_indexing
from orchestrator import CrawlerOrchestrator

BACKEND_DIR = Path(__file__).resolve().parents[1]
UNUSED_URL = "postgresql://unused@127.0.0.1:5432/unused_test"
# What the crawler role must never load: the search index, the landings catalogue, the facts
# cache, the revalidate hook and its targets, and the search-engine notices (and the search
# service above them).
CACHE_MODULES = (
    "app.public_search_index",
    "app.landings",
    "app.title_facts_cache",
    "app.catalogue_revalidate",
    "app.catalogue_targets",
    "app.search_indexing",
    "app.search",
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    catalogue_rebuild.reset_for_tests()
    search_indexing.reset_role_log_for_tests()
    yield
    catalogue_rebuild.reset_for_tests()
    search_indexing.reset_role_log_for_tests()


def _ids(n):
    return [str(uuid.uuid4()) for _ in range(n)]


# --- the role itself ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, role",
    [(None, "all"), ("", "all"), ("   ", "all"), ("all", "all"), ("web", "web"),
     (" Web ", "web"), ("CRAWLER", "crawler")],
)
def test_the_role_defaults_to_all_and_reads_the_three_names(monkeypatch, raw, role):
    if raw is None:
        monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    else:
        monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", raw)
    assert db_connect.process_role() == role
    assert db_connect.PROCESS_ROLES == ("all", "web", "crawler")


@pytest.mark.parametrize("raw", ["worker", "webb", "all,web", "1", "scheduler"])
def test_an_unknown_role_is_refused_with_a_clear_message(monkeypatch, raw):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", raw)
    with pytest.raises(db_connect.ProcessRoleError) as refused:
        db_connect.process_role()
    text = str(refused.value)
    assert "AIDJOBS_PROCESS_ROLE must be one of all, web, crawler" in text
    assert repr(raw) in text
    with pytest.raises(db_connect.ProcessRoleError):
        CrawlerOrchestrator(UNUSED_URL)


_KEPT_ENV = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "HOME",
             "USERPROFILE", "PYTHONPATH")


def _import_main(role):
    env = {k: os.environ[k] for k in _KEPT_ENV if k in os.environ}
    env.update(AIDJOBS_DISABLE_SCHEDULER="true", AIDJOBS_ENV="production",
               COOKIE_SECRET="test-secret-for-role-checks", PYTHONIOENCODING="utf-8")
    if role is not None:
        env["AIDJOBS_PROCESS_ROLE"] = role
    code = (
        "import dotenv\n"
        "dotenv.load_dotenv = lambda *args, **kwargs: False\n"
        "import main\n"
        "print('ROLE=' + main.PROCESS_ROLE)\n"
    )
    return subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True,
        text=True, encoding="utf-8", timeout=300,
    )


def test_the_website_fails_at_startup_on_a_role_it_cannot_run():
    """An unknown value, or the crawl program's role, stops the website before it serves."""
    unknown = _import_main("bogus")
    assert unknown.returncode != 0
    assert "AIDJOBS_PROCESS_ROLE must be one of all, web, crawler" in unknown.stderr
    crawler = _import_main("crawler")
    assert crawler.returncode != 0
    assert "AIDJOBS_PROCESS_ROLE=crawler is the crawl program's role" in crawler.stderr
    for role, expected in ((None, "all"), ("web", "web")):
        started = _import_main(role)
        assert started.returncode == 0, started.stderr[-3000:]
        assert f"ROLE={expected}" in started.stdout


# --- the website's startup by role ----------------------------------------------------------


@pytest.fixture
def lifespan_spies(monkeypatch):
    import main
    from app import public_search_index

    calls = {"pass": 0, "scheduler": 0, "stop": 0, "signals": 0, "signals_cancelled": 0}

    async def startup_pass(*args, **kwargs):
        calls["pass"] += 1

    async def start_scheduler(db_url):
        calls["scheduler"] += 1

    async def stop_scheduler():
        calls["stop"] += 1

    async def signal_loop(*args, **kwargs):
        calls["signals"] += 1
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            calls["signals_cancelled"] += 1
            raise

    monkeypatch.setattr(catalogue_rebuild, "ensure_startup_pass", startup_pass)
    monkeypatch.setattr(orchestrator, "start_scheduler", start_scheduler)
    monkeypatch.setattr(orchestrator, "stop_scheduler", stop_scheduler)
    monkeypatch.setattr(catalogue_rebuild, "catalogue_signal_loop", signal_loop)
    monkeypatch.setattr(public_search_index, "index_ready", lambda: True)
    monkeypatch.setenv("AIDJOBS_DB_URL", UNUSED_URL)
    return main, calls


def _run_lifespan(main, calls, until):
    from fastapi.testclient import TestClient

    with TestClient(main.app):
        deadline = time.monotonic() + 5
        while not until(calls) and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.05)


def test_role_all_starts_the_scheduler_once_and_reads_no_signals(lifespan_spies):
    main, calls = lifespan_spies
    _run_lifespan(main, calls, lambda c: c["scheduler"] >= 1)
    assert calls == {"pass": 1, "scheduler": 1, "stop": 1, "signals": 0, "signals_cancelled": 0}


def test_role_web_never_starts_the_scheduler_and_consumes_signals(lifespan_spies, monkeypatch):
    main, calls = lifespan_spies
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    _run_lifespan(main, calls, lambda c: c["signals"] >= 1)
    assert calls == {"pass": 1, "scheduler": 0, "stop": 0, "signals": 1, "signals_cancelled": 1}


# --- the orchestrator by role ---------------------------------------------------------------


def _bare_orch(monkeypatch):
    for name in ("SimpleCrawler", "SimpleRSSCrawler", "SimpleAPICrawler"):
        monkeypatch.setattr(orchestrator, name, lambda db_url: None)
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    return CrawlerOrchestrator(UNUSED_URL)


class _Cursor:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.db.executed.append((sql, params))
        for marker, failure in self.db.failures.items():
            if marker in sql:
                raise failure
        self._answer = None
        for marker, answer in self.db.answers.items():
            if marker in sql:
                self._answer = answer

    def fetchone(self):
        return self._answer

    def fetchall(self):
        return self._answer or []


class _Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self, *args, **kwargs):
        return _Cursor(self.db)

    def commit(self):
        self.db.commits += 1

    def rollback(self):
        self.db.rollbacks += 1

    def close(self):
        self.db.closes += 1


class _Db:
    """A fake database: records every statement; answers or raises by a marker in the SQL."""

    def __init__(self):
        self.executed = []
        self.answers = {"INSERT INTO catalogue_signals": ("signal-id",)}
        self.failures = {}
        self.commits = self.rollbacks = self.closes = self.connects = 0
        self.connect_error = None

    def connect(self, retries=3, timeout=10):
        self.connects += 1
        if self.connect_error is not None:
            raise self.connect_error
        return _Conn(self)

    def signals(self):
        return [params for sql, params in self.executed if "INSERT INTO catalogue_signals" in sql]


@pytest.fixture
def finishing(monkeypatch):
    """An orchestrator whose finish commits at once; its other database work goes to a fake."""
    orch = _bare_orch(monkeypatch)
    db = _Db()
    orch.finishes = 0

    def finish(*args, **kwargs):
        orch.finishes += 1
        return True

    orch._finish = finish
    orch.health_score = lambda source_id: None
    orch._get_db_conn = db.connect
    return orch, db


@pytest.fixture
def website_steps(monkeypatch):
    """The website's three steps after a crawl, recorded instead of run."""
    from app import public_search_index

    calls = []
    monkeypatch.setattr(public_search_index, "drop_ids_or_schedule_rebuild",
                        lambda ids: calls.append(("drop", list(ids))))
    monkeypatch.setattr(catalogue_rebuild, "schedule_catalogue_rebuild",
                        lambda succeeded=True, loop=None, *, changed=True:
                        calls.append(("pass", changed)))
    monkeypatch.setattr(
        search_indexing, "schedule_notify_after_finish",
        lambda *, updated_ids=(), deleted_ids=(), succeeded=True, loop=None:
        calls.append(("notify", list(updated_ids), list(deleted_ids))),
    )
    return calls


def _crawl_result(created=(), updated=(), returned=(), expired=(), unsuppressed=()):
    return {
        "status": "ok", "message": "Found 3 jobs",
        "counts": {"found": 3, "inserted": len(created), "updated": len(updated), "skipped": 0},
        "duration_ms": 5,
        "created_ids": list(created), "updated_ids": list(updated),
        "returned_ids": list(returned), "expired_ids": list(expired),
        "unsuppressed_ids": list(unsuppressed),
    }


def test_the_web_role_refuses_to_start_the_scheduler(monkeypatch, caplog):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    orch = _bare_orch(monkeypatch)
    db = _Db()
    orch._get_db_conn = db.connect
    caplog.set_level(logging.INFO, logger="orchestrator")
    asyncio.run(orch.start())
    assert not orch.running
    assert (orch._scheduler_task, orch._recovery_task, orch._lease_task) == (None, None, None)
    assert db.connects == 0, "the web role does not even look for the lease"
    refused = [r for r in caplog.records if "AIDJOBS_PROCESS_ROLE=web" in r.getMessage()]
    assert len(refused) == 1 and refused[0].levelno == logging.WARNING
    assert orchestrator.runs_scheduler("all") and orchestrator.runs_scheduler("crawler")
    assert not orchestrator.runs_scheduler("web")


def test_the_module_start_also_refuses_in_the_web_role(monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    orch = _bare_orch(monkeypatch)
    monkeypatch.setattr(orchestrator, "_orchestrator", orch)
    asyncio.run(orchestrator.start_scheduler(UNUSED_URL))
    assert not orch.running and orch._scheduler_task is None


def test_the_lease_names_the_crawler_role(monkeypatch):
    assert _bare_orch(monkeypatch)._lease_holder.role == "all"
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    assert _bare_orch(monkeypatch)._lease_holder.role == "crawler"


def _quiet_loops(orch):
    async def idle():
        while orch.running:
            await asyncio.sleep(0.01)

    orch.recovery_loop = idle
    orch.lease_loop = idle
    orch.scheduler_loop = idle


@pytest.mark.parametrize("answer, starts", [((False,), False), ((True,), True)])
def test_the_crawler_role_needs_the_signal_table_to_crawl(monkeypatch, caplog, answer, starts):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch = _bare_orch(monkeypatch)
    db = _Db()
    db.answers[orchestrator.SIGNAL_TABLE_SQL] = answer
    orch._get_db_conn = db.connect
    _quiet_loops(orch)
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await orch.start()
        running = orch.running
        await orch.stop()
        return running

    assert asyncio.run(scenario()) is starts
    assert [sql for sql, _p in db.executed] == [orchestrator.SIGNAL_TABLE_SQL]
    assert db.closes == db.connects == 1
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    if starts:
        assert not errors
    else:
        assert len(errors) == 1 and "catalogue_signals" in errors[0]


def test_the_crawler_role_starts_when_the_table_check_cannot_reach_the_database(
    monkeypatch, caplog
):
    """A database blip at startup must not leave the crawl program idle until a restart; the
    signal writer reports a missing table on its own."""
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch = _bare_orch(monkeypatch)
    db = _Db()
    db.connect_error = psycopg2.OperationalError("connection refused")
    orch._get_db_conn = db.connect
    _quiet_loops(orch)
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await orch.start()
        running = orch.running
        await orch.stop()
        return running

    assert asyncio.run(scenario()) is True
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING
                and "catalogue_signals" in r.getMessage()]
    assert len(warnings) == 1


def test_a_broken_connection_during_the_table_check_still_answers_unknown(monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch = _bare_orch(monkeypatch)
    db = _Db()
    db.failures[orchestrator.SIGNAL_TABLE_SQL] = psycopg2.OperationalError("server closed")

    class BrokenConn(_Conn):
        closed = 2

        def rollback(self):
            raise psycopg2.InterfaceError("connection already closed")

        def close(self):
            raise psycopg2.InterfaceError("connection already closed")

    orch._get_db_conn = lambda retries=3, timeout=10: BrokenConn(db)
    assert orch._signal_table_state() is None


def test_an_unreadable_lock_table_reports_no_open_runs_instead_of_failing(monkeypatch):
    from app import crawler_admin

    db = _Db()
    db.answers = {
        "next_run_at IS NULL": {"count": 2},
        "to_regclass('public.scheduler_lease')": {"present": False},
    }
    db.failures["FROM crawl_locks"] = RuntimeError("permission denied for table crawl_locks")
    monkeypatch.setattr(orchestrator, "current_orchestrator", lambda: None)
    status = crawler_admin.crawl_status_from_db(_Conn(db))
    assert status["locked"] == 0 and status["in_flight"] == 0
    assert status["due_count"] == 2 and status["scheduler"]["source"] == "none"
    assert sum("FROM crawl_locks" in sql for sql, _p in db.executed) == 1


def test_role_all_starts_without_looking_for_the_signal_table(monkeypatch):
    orch = _bare_orch(monkeypatch)
    db = _Db()
    orch._get_db_conn = db.connect
    _quiet_loops(orch)

    async def scenario():
        await orch.start()
        running = orch.running
        await orch.stop()
        return running

    assert asyncio.run(scenario()) is True
    assert db.executed == []


# Check 1: a crawl finish in the crawler role.


def test_a_crawler_finish_writes_one_signal_and_none_of_the_website_steps(
    monkeypatch, finishing, website_steps
):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, db = finishing
    created, updated, returned, expired, unsuppressed = (_ids(1) for _ in range(5))
    source_id, run_id = _ids(2)
    result = _crawl_result(created, updated, returned, expired, unsuppressed)
    ok = asyncio.run(orch.finish_run({"id": source_id, "org_name": "Example"}, run_id, result))
    assert ok is True and orch.finishes == 1
    assert website_steps == []
    assert db.signals() == [{
        "origin": "crawl", "source_id": source_id, "run_id": run_id, "changed": True,
        "expired_ids": expired, "updated_ids": created + updated + returned + unsuppressed,
    }]
    assert db.commits == 1 and db.closes == db.connects == 1


def test_a_crawl_that_changed_nothing_signals_changed_false(monkeypatch, finishing, website_steps):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, db = finishing
    source_id, run_id = _ids(2)
    asyncio.run(orch.finish_run({"id": source_id}, run_id, _crawl_result()))
    assert [(s["changed"], s["expired_ids"], s["updated_ids"]) for s in db.signals()] == [
        (False, [], [])
    ]
    # Unknown (no id lists, e.g. an interrupted run) counts as changed, as in role all.
    asyncio.run(orch.finish_run({"id": source_id}, run_id,
                                orchestrator._interrupted_result("stopped")))
    assert db.signals()[-1]["changed"] is True
    assert website_steps == []


def test_an_enrich_finish_signals_with_the_enrich_origin(monkeypatch, finishing):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, db = finishing
    updated = _ids(2)
    source_id, run_id = _ids(2)
    asyncio.run(orch.finish_run({"id": source_id}, run_id, _crawl_result(updated=updated),
                                mode="enrich"))
    assert [(s["origin"], s["updated_ids"]) for s in db.signals()] == [("enrich", updated)]


def test_role_all_finishes_exactly_as_before_and_writes_no_signal(finishing, website_steps):
    orch, db = finishing
    created, updated, returned, expired, unsuppressed = (_ids(1) for _ in range(5))
    source_id, run_id = _ids(2)
    result = _crawl_result(created, updated, returned, expired, unsuppressed)
    assert asyncio.run(orch.finish_run({"id": source_id}, run_id, result)) is True
    assert website_steps == [
        ("drop", expired),
        ("pass", True),
        ("notify", created + updated + returned + unsuppressed, expired),
    ]
    assert db.executed == [] and db.connects == 0


@pytest.mark.parametrize("failure, once", [
    (psycopg2.errors.UndefinedTable('relation "catalogue_signals" does not exist'), True),
    (psycopg2.OperationalError("server closed the connection"), False),
])
def test_a_signal_that_cannot_be_written_never_fails_or_repeats_the_finish(
    monkeypatch, finishing, website_steps, caplog, failure, once
):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, db = finishing
    db.failures["INSERT INTO catalogue_signals"] = failure
    caplog.set_level(logging.INFO, logger="orchestrator")
    source_id, run_id = _ids(2)
    for _ in range(2):
        assert asyncio.run(orch.finish_run({"id": source_id}, run_id,
                                           _crawl_result(expired=_ids(1)))) is True
    assert orch.finishes == 2, "the finish itself is never retried for a signal"
    assert website_steps == [], "and the crawler role never falls back to the website's steps"
    assert db.rollbacks == 2 and db.closes == db.connects == 2
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == (1 if once else 2)
    assert all("catalogue signal" in e for e in errors)


# Check 1: the daily pass in the crawler role.


def _daily(orch, immediate, shelf, dropped=0):
    orch._daily_pass_prepare = lambda: {"immediate_deleted_ids": list(immediate),
                                        "d7_ready": True, "day": None}
    orch._daily_pass_apply_shelf = lambda d7_ready=True, day=None: {}
    orch._daily_pass_combine = lambda prepared, shelf_part: {
        "expired_ids": list(immediate) + list(shelf), "shelf_expired_ids": list(shelf),
        "descriptions_dropped": dropped,
    }


def _no_website_daily(orch):
    def refuse(*args, **kwargs):
        raise AssertionError("the crawler role ran a website step")

    orch._notify_daily_deleted = refuse
    orch._schedule_catalogue_after_daily_pass = refuse


def _daily_signal(expired, changed=True):
    return {"origin": "daily_pass", "source_id": None, "run_id": None, "changed": changed,
            "expired_ids": list(expired), "updated_ids": []}


def test_the_daily_pass_in_the_crawler_role_signals_before_and_after_the_shelf_probes(
    monkeypatch, finishing
):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, db = finishing
    immediate, shelf = _ids(2), _ids(1)
    _daily(orch, immediate, shelf)
    _no_website_daily(orch)
    asyncio.run(orch.daily_pass_once())
    assert db.signals() == [_daily_signal(immediate), _daily_signal(shelf)]


@pytest.mark.parametrize("immediate, shelf, dropped, expected", [
    (2, 0, 0, ["immediate"]),          # no second row for the same change
    (0, 0, 3, ["changed"]),            # descriptions dropped: a pass, no ids
    (0, 0, 0, []),                     # nothing changed: nothing written
    (0, 1, 0, ["shelf"]),
    (1, 0, 2, ["immediate", "changed"]),
])
def test_the_daily_pass_signals_only_what_changed(monkeypatch, finishing, immediate, shelf,
                                                  dropped, expected):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, db = finishing
    first, later = _ids(immediate), _ids(shelf)
    _daily(orch, first, later, dropped)
    _no_website_daily(orch)
    asyncio.run(orch.daily_pass_once())
    rows = {"immediate": _daily_signal(first), "shelf": _daily_signal(later),
            "changed": _daily_signal([])}
    assert db.signals() == [rows[name] for name in expected]


def test_the_daily_pass_in_role_all_runs_the_website_steps_as_before(finishing):
    orch, db = finishing
    immediate, shelf = _ids(2), _ids(1)
    _daily(orch, immediate, shelf)
    calls = []
    orch._notify_daily_deleted = lambda ids: calls.append(("deleted", list(ids)))
    orch._schedule_catalogue_after_daily_pass = lambda outcome: calls.append(("pass",))
    asyncio.run(orch.daily_pass_once())
    assert calls == [("deleted", immediate), ("deleted", shelf), ("pass",)]
    assert db.executed == []


_NO_IMPORT_SCRIPT = r"""
import asyncio, json, os, sys, uuid
import dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False
import orchestrator
from app import catalogue_rebuild

for name in ("SimpleCrawler", "SimpleRSSCrawler", "SimpleAPICrawler"):
    setattr(orchestrator, name, lambda db_url: None)

written = []

class Cur:
    def __enter__(self): return self
    def __exit__(self, *exc): return False
    def execute(self, sql, params=None):
        if "catalogue_signals" in sql:
            written.append(params)
    def fetchone(self): return ("signal-id",)

class Conn:
    def cursor(self, *a, **k): return Cur()
    def commit(self): pass
    def rollback(self): pass
    def close(self): pass

def ran(name):
    def record(*args, **kwargs):
        raise SystemExit("the crawler role ran " + name)
    return record

for name in ("schedule_catalogue_rebuild", "run_startup_pass",
             "_rebuild_pass_keep_previous_on_error"):
    if os.environ.get("AIDJOBS_PROCESS_ROLE") == "crawler":
        setattr(catalogue_rebuild, name, ran(name))

orch = orchestrator.CrawlerOrchestrator("postgresql://unused@127.0.0.1:5432/unused_test")
orch._finish = lambda *a, **k: True
orch.health_score = lambda sid: None
orch._get_db_conn = lambda *a, **k: Conn()
ids = lambda: [str(uuid.uuid4())]
result = {"status": "ok", "message": "", "counts": {}, "duration_ms": 1,
          "created_ids": ids(), "updated_ids": ids(), "returned_ids": ids(),
          "expired_ids": ids(), "unsuppressed_ids": ids()}
source = {"id": str(uuid.uuid4()), "org_name": "Example"}
asyncio.run(orch.finish_run(source, str(uuid.uuid4()), result))
orch._daily_pass_prepare = lambda: {"immediate_deleted_ids": ids(), "d7_ready": True, "day": None}
orch._daily_pass_apply_shelf = lambda d7_ready=True, day=None: {}
orch._daily_pass_combine = lambda p, s: {"expired_ids": ids(), "shelf_expired_ids": ids(),
                                          "descriptions_dropped": 1}
asyncio.run(orch.daily_pass_once())
print("RESULT=" + json.dumps({
    "loaded": [m for m in %(modules)r if m in sys.modules],
    "signals": len(written),
}))
"""


def _run_isolated(role):
    env = {k: os.environ[k] for k in _KEPT_ENV if k in os.environ}
    env.update(PYTHONIOENCODING="utf-8", AIDJOBS_ENV="production")
    if role:
        env["AIDJOBS_PROCESS_ROLE"] = role
    script = _NO_IMPORT_SCRIPT % {"modules": CACHE_MODULES}
    done = subprocess.run([sys.executable, "-c", script], cwd=BACKEND_DIR, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == 0, done.stderr[-3000:]
    line = [ln for ln in done.stdout.splitlines() if ln.startswith("RESULT=")][-1]
    return json.loads(line[len("RESULT="):])


def test_the_crawler_role_never_loads_the_index_the_catalogue_or_the_facts_caches():
    """In a fresh process: a crawl finish and a daily pass as the crawler write signal rows and
    load none of the cache modules. The same script as role all loads them (the check works)."""
    crawler = _run_isolated("crawler")
    assert crawler == {"loaded": [], "signals": 3}
    everything = _run_isolated(None)
    assert everything["signals"] == 0
    assert {"app.public_search_index", "app.landings", "app.title_facts_cache"} <= set(
        everything["loaded"]
    )


def test_the_catalogue_pass_refuses_to_run_in_the_crawler_role(monkeypatch, caplog):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")

    def refuse(*args, **kwargs):
        raise AssertionError("the crawler role ran the catalogue pass")

    monkeypatch.setattr(catalogue_rebuild, "_spawn", refuse)
    monkeypatch.setattr(catalogue_rebuild, "_rebuild_pass_keep_previous_on_error", refuse)
    caplog.set_level(logging.INFO, logger="app.catalogue_rebuild")
    catalogue_rebuild.schedule_catalogue_rebuild(True, changed=True)
    catalogue_rebuild.schedule_catalogue_rebuild(True, changed=False)
    assert catalogue_rebuild.run_startup_pass() is None
    asyncio.run(catalogue_rebuild.ensure_startup_pass(timeout_s=1))
    assert not catalogue_rebuild._timer_armed and not catalogue_rebuild.pass_running()
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and "crawler" in errors[0]


def test_search_engine_notices_are_never_sent_by_the_crawler_role(monkeypatch, caplog):
    """S-2's note: the crawl program must not send (S-3 gives sending to one process)."""
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    monkeypatch.setenv("INDEXNOW_KEY", "k" * 32)

    def refuse(*args, **kwargs):
        raise AssertionError("the crawler role sent a notice")

    monkeypatch.setattr(search_indexing, "_load_job_rows", refuse)
    monkeypatch.setattr(search_indexing, "_submit_indexnow", refuse)
    caplog.set_level(logging.INFO, logger="app.search_indexing")
    search_indexing.schedule_notify_after_finish(updated_ids=_ids(1), deleted_ids=_ids(1))
    search_indexing.notify_job_url_changes(updated_ids=_ids(1), deleted_ids=_ids(1))
    assert not search_indexing.sends_notices_here()
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1 and "crawler" in warnings[0].getMessage()
    for role in ("all", "web"):
        monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", role)
        assert search_indexing.sends_notices_here()


# --- the signal rows ------------------------------------------------------------------------


def test_the_signal_row_carries_the_changed_flag_and_valid_unique_ids(caplog):
    db = _Db()
    cur = _Cursor(db)
    expired, updated = _ids(1), _ids(2)
    source_id, run_id = _ids(2)
    caplog.set_level(logging.WARNING, logger="app.catalogue_rebuild")
    signal_id = catalogue_rebuild.write_catalogue_signal(
        cur, origin="crawl", changed=False, source_id=source_id, run_id=run_id,
        expired_ids=expired + expired + ["not-a-uuid", None, ""], updated_ids=updated,
    )
    assert signal_id == "signal-id"
    (sql, params), = db.executed
    assert "INSERT INTO catalogue_signals" in sql
    # Ids mean a change (the table's CHECK says the same); a bad id is dropped, not fatal.
    assert params == {"origin": "crawl", "source_id": source_id, "run_id": run_id,
                      "changed": True, "expired_ids": expired, "updated_ids": updated}
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "not a UUID" in warnings[0].getMessage()
    # A deleted source or run must not lose the signal: both are looked up, NULL when gone.
    assert "(SELECT id FROM sources WHERE id = %(source_id)s::uuid)" in sql
    assert "(SELECT id FROM crawl_logs WHERE id = %(run_id)s::uuid)" in sql


def test_an_unknown_origin_writes_nothing():
    db = _Db()
    with pytest.raises(ValueError):
        catalogue_rebuild.write_catalogue_signal(_Cursor(db), origin="manual", changed=True)
    assert db.executed == []
    assert catalogue_rebuild.SIGNAL_ORIGINS == ("crawl", "enrich", "daily_pass")


def test_claiming_takes_unconsumed_rows_once_in_the_order_they_were_written():
    db = _Db()
    now = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
    a, b, c = _ids(3)
    db.answers["UPDATE catalogue_signals"] = [
        ("id-2", now + timedelta(seconds=1), "crawl", False, [], []),
        ("id-1", now, "daily_pass", True, [a], []),
        ("id-3", now + timedelta(seconds=1), "enrich", True, [], [b, c]),
    ]
    signals = catalogue_rebuild.claim_catalogue_signals(_Cursor(db), "web-host:42", limit=50)
    assert [s.id for s in signals] == ["id-1", "id-2", "id-3"]
    assert signals[0] == catalogue_rebuild.CatalogueSignal("id-1", now, "daily_pass", True, [a],
                                                           [])
    (sql, params), = db.executed
    for part in ("consumed_at IS NULL", "ORDER BY created_at, id", "FOR UPDATE SKIP LOCKED",
                 "consumed_at = now()", "consumed_by = %(consumer)s"):
        assert part in sql
    assert params == {"consumer": "web-host:42", "limit": 50}


def _signal(changed, expired=(), updated=()):
    return catalogue_rebuild.CatalogueSignal(
        str(uuid.uuid4()), datetime.now(timezone.utc), "crawl", changed, list(expired),
        list(updated),
    )


def test_applying_signals_runs_the_website_steps_of_each_finish_in_order(website_steps):
    a, b, c = _ids(3)
    catalogue_rebuild.apply_catalogue_signals([
        _signal(True, expired=[a], updated=[b]),
        _signal(False),
        _signal(True, updated=[c]),
    ])
    assert website_steps == [
        ("drop", [a]), ("pass", True), ("notify", [b], [a]),
        ("pass", False),
        ("pass", True), ("notify", [c], []),
    ]


def test_one_failing_step_does_not_stop_the_others(monkeypatch, website_steps, caplog):
    from app import public_search_index

    def broken(ids):
        raise RuntimeError("index busy")

    monkeypatch.setattr(public_search_index, "drop_ids_or_schedule_rebuild", broken)
    a, b = _ids(2)
    catalogue_rebuild.apply_catalogue_signals([_signal(True, expired=[a]),
                                               _signal(True, expired=[b])])
    assert website_steps == [("pass", True), ("notify", [], [a]),
                             ("pass", True), ("notify", [], [b])]
    assert len([r for r in caplog.records if r.levelno >= logging.ERROR]) == 2


def test_a_consumed_change_reaches_the_catalogue_pass_and_the_revalidate_hook(monkeypatch):
    """Check 2 end to end inside the website: a signal from the crawl program arms the pass,
    whose success calls the revalidate hook; an unchanged one arms an idle pass, no hook."""
    from app import catalogue_revalidate, public_search_index

    passes, hooks = [], []
    monkeypatch.setattr(catalogue_rebuild, "DEBOUNCE_S", 0.0)
    monkeypatch.setattr(catalogue_rebuild, "_rebuild_pass_keep_previous_on_error",
                        lambda: passes.append(1) or True)
    monkeypatch.setattr(catalogue_revalidate, "notify_frontend_catalogue_revalidate",
                        lambda **_: hooks.append(1) or True)
    monkeypatch.setattr(public_search_index, "drop_ids_or_schedule_rebuild", lambda ids: None)
    monkeypatch.setattr(search_indexing, "schedule_notify_after_finish", lambda **kw: None)

    async def scenario():
        catalogue_rebuild.apply_catalogue_signals([_signal(True, expired=_ids(1))])
        for _ in range(300):
            if hooks:
                break
            await asyncio.sleep(0.01)

    asyncio.run(scenario())
    assert passes == [1] and hooks == [1]


# --- the website's consumer loop ------------------------------------------------------------


def _consumer(monkeypatch, outcomes):
    """catalogue_signal_loop with fast intervals; each claim returns the next outcome."""
    applied = []
    monkeypatch.setattr(catalogue_rebuild, "SIGNAL_POLL_S", 0.001)
    monkeypatch.setattr(catalogue_rebuild, "SIGNAL_NO_TABLE_POLL_S", 0.002)
    monkeypatch.setattr(catalogue_rebuild, "SIGNAL_RETRY_MAX_S", 0.004)
    monkeypatch.setattr(catalogue_rebuild, "apply_catalogue_signals",
                        lambda signals, loop=None: applied.append(list(signals)))
    pending = list(outcomes)

    def claim(consumer, prune):
        if not pending:
            return []
        outcome = pending.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(catalogue_rebuild, "consume_catalogue_signals_once", claim)

    async def run():
        task = asyncio.ensure_future(catalogue_rebuild.catalogue_signal_loop("web-host:1"))
        for _ in range(500):
            if not pending:
                break
            await asyncio.sleep(0.002)
        await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    return applied, run


def test_the_consumer_logs_a_missing_table_once_and_picks_it_up_when_it_appears(
    monkeypatch, caplog
):
    missing = psycopg2.errors.UndefinedTable('relation "catalogue_signals" does not exist')
    first = _signal(True)
    applied, run = _consumer(monkeypatch, [missing, missing, missing, [first]])
    caplog.set_level(logging.INFO, logger="app.catalogue_rebuild")
    asyncio.run(run())
    assert applied == [[first]]
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and "catalogue_signals" in errors[0]
    found = [r.getMessage() for r in caplog.records if "catalogue_signals table found" in
             r.getMessage()]
    assert len(found) == 1


def test_a_full_batch_is_followed_by_the_next_and_errors_warn_once(monkeypatch, caplog):
    full = [_signal(False) for _ in range(catalogue_rebuild.SIGNAL_BATCH)]
    rest = [_signal(True)]
    down = psycopg2.OperationalError("server closed the connection")
    applied, run = _consumer(monkeypatch, [down, down, full, rest])
    caplog.set_level(logging.INFO, logger="app.catalogue_rebuild")
    asyncio.run(run())
    assert applied == [full, rest]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_the_consumer_prunes_old_consumed_rows_about_hourly(monkeypatch):
    prunes = []
    monkeypatch.setattr(catalogue_rebuild, "SIGNAL_POLL_S", 0.001)
    monkeypatch.setattr(catalogue_rebuild, "apply_catalogue_signals", lambda s, loop=None: None)
    calls = {"n": 0}

    def claim(consumer, prune):
        calls["n"] += 1
        prunes.append(prune)
        return []

    monkeypatch.setattr(catalogue_rebuild, "consume_catalogue_signals_once", claim)

    async def run():
        task = asyncio.ensure_future(catalogue_rebuild.catalogue_signal_loop("web-host:1"))
        while calls["n"] < 5:
            await asyncio.sleep(0.002)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert prunes[0] is True and not any(prunes[1:5])
    assert catalogue_rebuild.SIGNAL_PRUNE_EVERY_S == 3600.0
    assert catalogue_rebuild.SIGNAL_KEEP_DAYS == 7


def test_the_retry_delay_stays_capped_after_thousands_of_failures():
    delay = catalogue_rebuild._signal_retry_delay
    assert delay(1) == catalogue_rebuild.SIGNAL_POLL_S
    assert delay(2) == 2 * catalogue_rebuild.SIGNAL_POLL_S
    for failures in (50, 1025, 2000, 10**6):
        assert delay(failures) == catalogue_rebuild.SIGNAL_RETRY_MAX_S


def test_a_lasting_claim_fault_warns_once_then_errors_at_the_cap(monkeypatch, caplog):
    denied = psycopg2.errors.InsufficientPrivilege("permission denied for catalogue_signals")
    last = _signal(True)
    applied, run = _consumer(monkeypatch, [denied] * 6 + [[last]])
    caplog.set_level(logging.INFO, logger="app.catalogue_rebuild")
    asyncio.run(run())
    assert applied == [[last]]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(warnings) == 1
    assert len(errors) == 1 and "InsufficientPrivilege" in errors[0]
    assert any("work again after 6 failure(s)" in r.getMessage() for r in caplog.records)


def test_an_unexpected_exit_of_the_signal_loop_is_logged(monkeypatch, caplog):
    async def broken_loop(consumer=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(catalogue_rebuild, "catalogue_signal_loop", broken_loop)
    caplog.set_level(logging.ERROR, logger="app.catalogue_rebuild")

    async def scenario():
        task = catalogue_rebuild.start_catalogue_signal_loop()
        with pytest.raises(RuntimeError):
            await task
        await asyncio.sleep(0)

    asyncio.run(scenario())
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and "stopped unexpectedly" in errors[0]


def test_a_cancelled_signal_loop_logs_nothing(monkeypatch, caplog):
    async def idle_loop(consumer=None):
        await asyncio.sleep(3600)

    monkeypatch.setattr(catalogue_rebuild, "catalogue_signal_loop", idle_loop)
    caplog.set_level(logging.ERROR, logger="app.catalogue_rebuild")

    async def scenario():
        task = catalogue_rebuild.start_catalogue_signal_loop()
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0)

    asyncio.run(scenario())
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_applying_signals_uses_the_crawler_connection_budget(monkeypatch, website_steps):
    from app import public_search_index

    budgets = []
    monkeypatch.setattr(public_search_index, "drop_ids_or_schedule_rebuild",
                        lambda ids: budgets.append(db_connect.current_budget()))
    monkeypatch.setattr(
        search_indexing, "schedule_notify_after_finish",
        lambda **kw: budgets.append(db_connect.current_budget()),
    )
    catalogue_rebuild.apply_catalogue_signals([_signal(True, expired=_ids(1))])
    assert budgets == ["crawler", "crawler"]
    assert db_connect.current_budget() != "crawler"
