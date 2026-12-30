"""S-4: the crawl program (crawl_worker.py): request consumer, heartbeat, stop handling.

No database here: the orchestrator and the database are fakes; the fake database runs the
program's own SQL constants against rows in memory. Real PostgreSQL (SKIP LOCKED, the table's
CHECKs, a real orchestrator in the crawler role, a real SIGTERM) is in test_crawl_worker_db.py.

Acceptance checks (tech-debt close-out plan, S-4; owner, 28 December 2026):
1. The program runs only as role crawler, and refuses anything else before it imports the
   orchestrator or touches the database.
2. Request consumer: while this process may run the scheduler (the lease's gate), each queued
   crawl_requests row is claimed, marked running and started as role all's crawl-now starts it;
   it becomes done or failed from its run's own result. A refused start says why.
3. Heartbeat: the program checks that its tasks still run (a dead one ends it with exit 1), tells
   systemd it is alive when asked, and logs a status line now and then.
4. Stop: SIGTERM or SIGINT stops new work, lets a request being started finish (bounded), stops
   the orchestrator (crawls interrupted, lease released), settles the requests and exits 0.
5. Role all (the website) never loads it. Since S-5 only the crawler's own systemd unit starts
   it (tests/test_crawler_cutover.py checks the units and the deploy order).
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import psycopg2
import psycopg2.errors
import pytest

import crawl_worker
from app import db_connect

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO = BACKEND_DIR.parents[1]
UNUSED_URL = "postgresql://unused@127.0.0.1:5432/unused_test"
HOLDER = "crawl-host:42:boot"
OTHER = "old-host:7:boot"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in ("AIDJOBS_PROCESS_ROLE", "AIDJOBS_DB_URL", "DATABASE_URL", "NOTIFY_SOCKET"):
        monkeypatch.delenv(name, raising=False)


def _now():
    return datetime.now(timezone.utc)


# --- fakes ----------------------------------------------------------------------------------


class _Cursor:
    def __init__(self, db):
        self.db = db
        self._rows = []
        self.rowcount = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.db.executed.append((sql, params))
        failure = self.db.fail_once.pop(id(sql), None) or self.db.failures.get(id(sql))
        if failure is not None:
            raise failure
        self._rows = list(self.db.run(sql, params) or [])
        self.rowcount = self.db.rowcount if sql is crawl_worker._PRUNE_SQL else len(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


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


class FakeDb:
    """crawl_requests, sources and crawl_logs in memory, changed by the program's own SQL."""

    def __init__(self):
        self.requests: dict = {}
        self.sources: dict = {}
        self.runs: dict = {}
        self.executed: list = []
        self.failures: dict = {}
        self.fail_once: dict = {}
        self.connect_error = None
        self.connects = self.commits = self.rollbacks = self.closes = 0
        self.rowcount = 0
        self._order = 0

    def fail(self, sql, failure, once=False):
        (self.fail_once if once else self.failures)[id(sql)] = failure

    def heal(self, sql):
        self.failures.pop(id(sql), None)

    def connect(self, retries=3, timeout=10):
        self.connects += 1
        if self.connect_error is not None:
            raise self.connect_error
        return _Conn(self)

    def add_source(self, name="Example", status="active", url=None):
        source_id = str(uuid.uuid4())
        self.sources[source_id] = {
            "id": source_id, "org_name": name,
            "careers_url": url or f"https://{name.lower()}.example.org/careers",
            "source_type": "html", "org_type": "ngo", "parser_hint": None,
            "crawl_frequency_days": 3, "consecutive_failures": 0, "consecutive_nochange": 0,
            "status": status, "last_crawl_status": None,
        }
        return source_id

    def queue(self, source_id, kind="crawl", **fields):
        self._order += 1
        request_id = str(uuid.uuid4())
        self.requests[request_id] = {
            "id": request_id, "source_id": source_id, "kind": kind, "requested_at": self._order,
            "requested_by": "test-admin", "status": "queued", "picked_at": None,
            "picked_by": None, "finished_at": None, "run_id": None, "result": None, **fields,
        }
        return request_id

    def count(self, sql):
        return sum(1 for s, _p in self.executed if s is sql)

    def run(self, sql, params):
        w = crawl_worker
        if sql is w._TIMEOUTS_SQL:
            return None
        if sql is w._SOURCE_SQL:
            source = self.sources.get(params["id"])
            return [dict(source)] if source else []
        if sql is w._CLAIM_SQL:
            queued = sorted((r for r in self.requests.values() if r["status"] == "queued"),
                            key=lambda r: (r["requested_at"], r["id"]))
            if not queued:
                return []
            row = queued[0]
            row.update(status="running", picked_at=_now(), picked_by=params["picked_by"])
            return [(row["id"], row["source_id"], row["kind"], row["requested_by"])]
        row = self.requests.get((params or {}).get("id"))
        if sql is w._ATTACH_SQL:
            if row and row["status"] == "running":
                row["run_id"] = params["run_id"] if params["run_id"] in self.runs else None
            return None
        if sql is w._CLOSE_SQL:
            if row and row["status"] == "running":
                assert len(params["result"]) <= 2000
                row.update(status=params["status"], finished_at=_now(), result=params["result"])
            return None
        if sql is w._SETTLE_SQL:
            settled = []
            for row in self.requests.values():
                run = self.runs.get(row["run_id"]) if row["status"] == "running" else None
                if run and run[0] != "running":
                    status = "done" if run[0] in ("ok", "warn") else "failed"
                    row.update(status=status, finished_at=_now(),
                               result=f"{run[0]}: {run[1] or ''}"[:2000])
                    settled.append((row["id"], status))
            return settled
        if sql is w._REQUEUE_SQL:
            again = []
            for row in self.requests.values():
                if (row["status"] == "running" and row["run_id"] is None
                        and row["picked_by"] != params["picked_by"]):
                    row.update(status="queued", picked_at=None, picked_by=None)
                    again.append((row["id"],))
            return again
        if sql is w._PRUNE_SQL:
            cutoff = _now() - timedelta(days=params["days"])
            gone = [k for k, r in self.requests.items()
                    if r["status"] in ("done", "failed", "cancelled") and r["finished_at"] < cutoff]
            for key in gone:
                del self.requests[key]
            self.rowcount = len(gone)
            return None
        raise AssertionError(f"unexpected SQL: {sql.strip()[:80]}")


class FakeOrch:
    """What the program uses of CrawlerOrchestrator, recorded."""

    def __init__(self, db):
        self.db = db
        self.running = False
        self.starts = True
        self.start_error = None
        self._tasks: set = set()
        self._scheduler_task = self._recovery_task = self._lease_task = None
        self._daily_task = None
        self._lease_state = "held"
        self._lease_holder = SimpleNamespace(holder_id=HOLDER)
        self.gate = asyncio.Event()
        self.gate.set()
        self.events: list = []
        self.stopped_at = None
        self.loops = {"scheduler": None, "recovery": None, "lease": None}
        self.crawl = lambda source: (self.new_run(), True)
        self.enrich = lambda source: (self.new_run(), True, None)

    def new_run(self, status="running", message=None):
        run_id = str(uuid.uuid4())
        self.db.runs[run_id] = (status, message)
        return run_id

    def _get_db_conn(self, retries=3, timeout=10):
        return self.db.connect(retries, timeout)

    async def _wait_for_lease(self):
        await self.gate.wait()

    async def _idle(self):
        while self.running:
            await asyncio.sleep(0.005)

    async def start(self):
        self.events.append("start")
        if self.start_error is not None:
            raise self.start_error
        if not self.starts:
            return
        self.running = True
        made = {name: (loop or self._idle)() for name, loop in self.loops.items()}
        self._scheduler_task = asyncio.ensure_future(made["scheduler"])
        self._recovery_task = asyncio.ensure_future(made["recovery"])
        self._lease_task = asyncio.ensure_future(made["lease"])

    async def stop(self):
        self.events.append("stop")
        self.stopped_at = len(self.db.executed)
        self.running = False
        tasks = [t for t in (self._scheduler_task, self._recovery_task, self._lease_task) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _answer(self, fn, source):
        answer = fn(source)
        if asyncio.iscoroutine(answer):
            answer = await answer
        return answer

    async def start_manual_run(self, source):
        self.events.append(("crawl", source["id"]))
        return await self._answer(self.crawl, source)

    async def start_manual_enrich_run(self, source):
        self.events.append(("enrich", source["id"]))
        return await self._answer(self.enrich, source)


@pytest.fixture
def fake(monkeypatch):
    db = FakeDb()
    orch = FakeOrch(db)
    worker = crawl_worker.CrawlWorker(UNUSED_URL, orch=orch, handle_signals=False)
    for name, value in (("REQUEST_POLL_SECONDS", 0.01), ("HEARTBEAT_SECONDS", 0.01),
                        ("REQUEST_NO_TABLE_POLL_SECONDS", 0.02),
                        ("REQUEST_RETRY_MAX_SECONDS", 0.04), ("REQUEST_DRAIN_SECONDS", 2.0)):
        monkeypatch.setattr(crawl_worker, name, value)
    notes: list = []
    monkeypatch.setattr(crawl_worker, "sd_notify", lambda message: notes.append(message) or True)
    closed: list = []
    monkeypatch.setattr(db_connect.POOL, "close_idle", lambda: closed.append(True))
    return SimpleNamespace(db=db, orch=orch, worker=worker, notes=notes, closed_idle=closed)


async def _until(check, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError("the expected state was not reached")
        await asyncio.sleep(0.005)


def _run(f, until=lambda: True, then=None, timeout=5.0):
    """Run the program until `until` holds, call `then`, request a stop; the exit code."""
    async def scenario():
        task = asyncio.ensure_future(f.worker.run())
        await _until(lambda: until() or task.done(), timeout)
        if then is not None:
            await then()
        f.worker.request_stop()
        return await asyncio.wait_for(task, 10)

    return asyncio.run(scenario())


def _serve(f, prune=False):
    return asyncio.run(f.worker.serve_requests_once(prune))


def _messages(caplog, level=logging.INFO):
    return [r.getMessage() for r in caplog.records
            if r.name == "crawl_worker" and r.levelno >= level]


# --- check 1: only the crawler role ---------------------------------------------------------


@pytest.mark.parametrize("role, says", [
    (None, "AIDJOBS_PROCESS_ROLE=all: the crawl program runs only as crawler"),
    ("all", "AIDJOBS_PROCESS_ROLE=all: the crawl program runs only as crawler"),
    ("web", "AIDJOBS_PROCESS_ROLE=web: the crawl program runs only as crawler"),
    ("worker", "AIDJOBS_PROCESS_ROLE must be one of all, web, crawler"),
])
def test_only_the_crawler_role_may_run_the_program(monkeypatch, role, says):
    if role is not None:
        monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", role)
    monkeypatch.setenv("AIDJOBS_DB_URL", UNUSED_URL)
    with pytest.raises(crawl_worker.RefusedToStart) as refused:
        crawl_worker.program_settings()
    assert says in str(refused.value)


def test_the_crawler_role_needs_a_database_url(monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    with pytest.raises(crawl_worker.RefusedToStart) as refused:
        crawl_worker.program_settings()
    assert "AIDJOBS_DB_URL" in str(refused.value)
    monkeypatch.setenv("DATABASE_URL", UNUSED_URL)
    assert crawl_worker.program_settings() == UNUSED_URL
    monkeypatch.setenv("AIDJOBS_DB_URL", UNUSED_URL + "_first")
    assert crawl_worker.program_settings() == UNUSED_URL + "_first"


_KEPT_ENV = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "HOME",
             "USERPROFILE", "PYTHONPATH")


def _child(code, env=None, timeout=120):
    base = {k: os.environ[k] for k in _KEPT_ENV if k in os.environ}
    base.update(PYTHONIOENCODING="utf-8", **(env or {}))
    script = "import dotenv\ndotenv.load_dotenv = lambda *args, **kwargs: False\n" + code
    return subprocess.run([sys.executable, "-c", script], cwd=BACKEND_DIR, env=base,
                          capture_output=True, text=True, encoding="utf-8", timeout=timeout)


_AS_A_SCRIPT = """
import runpy, sys
import psycopg2
def refuse(*args, **kwargs):
    print("CONNECTED")
    raise SystemExit(99)
psycopg2.connect = refuse
try:
    runpy.run_path("crawl_worker.py", run_name="__main__")
finally:
    print("ORCHESTRATOR=" + str("orchestrator" in sys.modules))
"""


@pytest.mark.parametrize("env, says", [
    ({}, "AIDJOBS_PROCESS_ROLE=all"),
    ({"AIDJOBS_PROCESS_ROLE": "web", "AIDJOBS_DB_URL": UNUSED_URL}, "AIDJOBS_PROCESS_ROLE=web"),
    ({"AIDJOBS_PROCESS_ROLE": "bogus"}, "must be one of all, web, crawler"),
    ({"AIDJOBS_PROCESS_ROLE": "crawler"}, "AIDJOBS_DB_URL"),
])
def test_a_refused_start_exits_2_before_the_orchestrator_or_the_database(env, says):
    done = _child(_AS_A_SCRIPT, env)
    assert done.returncode == crawl_worker.EXIT_CONFIG == 2, done.stderr[-2000:]
    assert "not started" in done.stderr and says in done.stderr
    assert "CONNECTED" not in done.stdout
    assert "ORCHESTRATOR=False" in done.stdout


def test_importing_the_program_loads_no_crawl_or_website_module():
    """The orchestrator reads settings (AIDJOBS_CRAWL_CONCURRENCY) when it is imported, so the
    program imports it only after load_dotenv; and it never loads the website's caches."""
    done = _child(
        "import sys\nimport crawl_worker\n"
        "names = ('orchestrator', 'crawler_v2.simple_crawler', 'main', 'app.crawler_admin',"
        " 'app.public_search_index', 'app.landings', 'app.title_facts_cache',"
        " 'app.catalogue_revalidate', 'app.search_indexing', 'app.search')\n"
        "print('LOADED=' + ','.join(n for n in names if n in sys.modules))\n"
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert "LOADED=\n" in done.stdout


# --- check 5: role all and production -------------------------------------------------------


def test_the_website_never_loads_the_crawl_program():
    env = {"AIDJOBS_DISABLE_SCHEDULER": "true", "AIDJOBS_ENV": "production",
           "COOKIE_SECRET": "test-secret-for-role-checks"}
    done = _child("import sys\nimport main\nprint('LOADED=' + str('crawl_worker' in sys.modules))"
                  "\nprint('ROLE=' + main.PROCESS_ROLE)\n", env, timeout=300)
    assert done.returncode == 0, done.stderr[-3000:]
    assert "LOADED=False" in done.stdout and "ROLE=all" in done.stdout
    runtime = [BACKEND_DIR / "main.py", BACKEND_DIR / "orchestrator.py",
               *sorted((BACKEND_DIR / "app").glob("*.py")),
               *sorted((BACKEND_DIR / "crawler_v2").glob("*.py"))]
    assert not [p.name for p in runtime if "crawl_worker" in p.read_text(encoding="utf-8")]


def test_only_the_crawler_unit_starts_the_crawl_program():
    """S-5: the crawler's systemd unit is the one deploy file that runs this program; the
    website unit runs the website as role web."""
    deploy = [*sorted(p for p in (REPO / "infra").rglob("*") if p.is_file()),
              *sorted((BACKEND_DIR / "scripts").glob("*.sh")),
              *sorted((REPO / "scripts").glob("*.sh")),
              REPO / ".github" / "workflows" / "deploy-lightsail.yml"]
    assert len(deploy) > 10
    named = [p.relative_to(REPO).as_posix() for p in deploy
             if "crawl_worker" in p.read_text(encoding="utf-8", errors="replace")]
    assert named == ["infra/lightsail/aidjobs-crawler.service"]
    crawler = (REPO / "infra" / "lightsail" / "aidjobs-crawler.service").read_text(
        encoding="utf-8")
    starts = [line for line in crawler.splitlines() if line.startswith("ExecStart=")]
    assert len(starts) == 1 and starts[0].endswith("/crawl_worker.py")
    assert "AIDJOBS_PROCESS_ROLE=crawler" in starts[0]
    unit = (REPO / "infra" / "lightsail" / "aidjobs-backend.service").read_text(encoding="utf-8")
    starts = [line for line in unit.splitlines() if line.startswith("ExecStart=")]
    assert len(starts) == 1 and "uvicorn main:app" in starts[0]
    assert "AIDJOBS_PROCESS_ROLE=web" in starts[0]
    assert [p.name for p in (REPO / "infra").rglob("*crawler*.service")] == [
        "aidjobs-crawler.service"]


# --- starting -------------------------------------------------------------------------------


def test_a_scheduler_that_does_not_start_ends_the_program_with_exit_3(fake, caplog):
    fake.orch.starts = False
    caplog.set_level(logging.INFO)
    assert asyncio.run(fake.worker.run()) == crawl_worker.EXIT_NOT_STARTED == 3
    assert fake.orch.events == ["start"]
    assert fake.db.executed == [] and fake.notes == []
    assert any("did not start" in m for m in _messages(caplog, logging.ERROR))


def test_a_start_that_raises_ends_the_program_with_exit_1(fake, caplog):
    fake.orch.start_error = RuntimeError("database at postgresql://u:pw@db.example/x is down")
    caplog.set_level(logging.INFO)
    assert asyncio.run(fake.worker.run()) == crawl_worker.EXIT_FAILED == 1
    errors = _messages(caplog, logging.ERROR)
    assert len(errors) == 1 and "could not start" in errors[0] and "pw@" not in errors[0]


def test_a_clean_run_says_ready_and_stopping_and_exits_0(fake):
    assert _run(fake, lambda: fake.db.count(crawl_worker._CLAIM_SQL) >= 2) == 0
    assert fake.orch.events == ["start", "stop"]
    assert fake.notes[0] == "READY=1" and fake.notes[-1] == "STOPPING=1"
    assert fake.closed_idle == [True]
    assert fake.db.connects == fake.db.closes


# --- check 2: the request consumer ----------------------------------------------------------


def test_a_queued_crawl_request_is_claimed_started_and_settled_from_its_run(fake, caplog):
    caplog.set_level(logging.INFO)
    source_id = fake.db.add_source("Alpha")
    request_id = fake.db.queue(source_id)
    assert _serve(fake) == 1
    row = fake.db.requests[request_id]
    assert (row["status"], row["picked_by"]) == ("running", fake.worker.holder)
    assert fake.worker.holder.startswith(HOLDER) and fake.worker.holder != HOLDER
    assert row["picked_at"] is not None and row["run_id"] in fake.db.runs
    assert fake.orch.events == [("crawl", source_id)]
    assert fake.worker.served == 1

    _serve(fake)
    assert fake.db.requests[request_id]["status"] == "running", "the run is still running"
    fake.db.runs[row["run_id"]] = ("ok", "Found 3 jobs")
    _serve(fake)
    assert (row["status"], row["result"]) == ("done", "ok: Found 3 jobs")
    assert row["finished_at"] is not None
    assert fake.orch.events == [("crawl", source_id)], "started once"
    assert any("1 crawl request(s) finished (1 done, 0 failed)" in m for m in _messages(caplog))


@pytest.mark.parametrize("status, message, outcome", [
    ("warn", "Found 0 jobs", "done"),
    ("fail", "Timed out after 15 minutes", "failed"),
    ("interrupted", "Interrupted: no free crawl slot", "failed"),
])
def test_a_request_follows_its_runs_outcome(fake, status, message, outcome):
    request_id = fake.db.queue(fake.db.add_source())
    _serve(fake)
    row = fake.db.requests[request_id]
    fake.db.runs[row["run_id"]] = (status, message)
    _serve(fake)
    assert (row["status"], row["result"]) == (outcome, f"{status}: {message}")


def test_the_source_handed_to_the_orchestrator_is_the_admin_routes_row(fake):
    seen = []
    fake.orch.crawl = lambda source: seen.append(source) or (fake.orch.new_run(), True)
    source_id = fake.db.add_source("Beta")
    fake.db.queue(source_id)
    _serve(fake)
    assert seen == [fake.db.sources[source_id]]
    assert set(seen[0]) == {
        "id", "org_name", "careers_url", "source_type", "org_type", "parser_hint",
        "crawl_frequency_days", "consecutive_failures", "consecutive_nochange", "status",
        "last_crawl_status",
    }


def test_an_enrich_request_starts_an_enrich_run_not_a_crawl(fake):
    source_id = fake.db.add_source("UNICEF", url="https://jobs.unicef.org/en-us/listing/")
    request_id = fake.db.queue(source_id, kind="enrich")
    _serve(fake)
    assert fake.orch.events == [("enrich", source_id)]
    assert fake.db.requests[request_id]["run_id"] in fake.db.runs


@pytest.mark.parametrize("reason", ["quiet", "not_unicef", "pending", "deleted", "missing",
                                    "locked", None])
def test_an_enrich_the_orchestrator_refuses_fails_with_the_reason(fake, reason):
    fake.orch.enrich = lambda source: (None, False, reason)
    request_id = fake.db.queue(fake.db.add_source(), kind="enrich")
    _serve(fake)
    row = fake.db.requests[request_id]
    expected = crawl_worker.ENRICH_REFUSALS.get(reason, crawl_worker.SOURCE_LOCKED)
    assert (row["status"], row["result"], row["run_id"]) == ("failed", expected, None)
    assert row["finished_at"] is not None
    assert "one hour" in crawl_worker.ENRICH_REFUSALS["quiet"]


@pytest.mark.parametrize("kind, answer", [("crawl", lambda run: (run, False)),
                                          ("enrich", lambda run: (run, False, "locked"))])
def test_a_request_for_a_source_already_crawling_follows_that_run(fake, kind, answer):
    live = fake.orch.new_run()
    setattr(fake.orch, kind, lambda source: answer(live))
    request_id = fake.db.queue(fake.db.add_source(), kind=kind)
    _serve(fake)
    assert fake.db.requests[request_id]["run_id"] == live
    fake.db.runs[live] = ("ok", "Found 1 jobs")
    _serve(fake)
    assert fake.db.requests[request_id]["status"] == "done"


@pytest.mark.parametrize("status, message", [
    ("deleted", "SOURCE_DELETED"), ("pending_validation", "SOURCE_PENDING"),
])
def test_a_deleted_or_pending_source_is_refused_without_the_orchestrator(fake, status, message):
    request_id = fake.db.queue(fake.db.add_source(status=status))
    _serve(fake)
    row = fake.db.requests[request_id]
    assert (row["status"], row["result"]) == ("failed", getattr(crawl_worker, message))
    assert fake.orch.events == []


def test_a_source_that_is_gone_or_an_unknown_kind_is_refused(fake):
    gone = fake.db.queue(str(uuid.uuid4()))
    odd = fake.db.queue(fake.db.add_source(), kind="reindex")
    _serve(fake)
    assert fake.db.requests[gone]["result"] == crawl_worker.SOURCE_GONE
    assert fake.db.requests[odd]["result"] == crawl_worker.UNKNOWN_KIND
    assert fake.orch.events == []


def test_a_crawl_the_orchestrator_does_not_start_says_why(fake):
    source_id = fake.db.add_source()

    def turned_pending(source):
        fake.db.sources[source_id]["status"] = "pending_validation"
        return None, False

    fake.orch.crawl = turned_pending
    pending = fake.db.queue(source_id)
    _serve(fake)
    assert fake.db.requests[pending]["result"] == crawl_worker.SOURCE_PENDING
    fake.db.sources[source_id]["status"] = "active"
    fake.orch.crawl = lambda source: (None, False)
    locked = fake.db.queue(source_id)
    _serve(fake)
    assert fake.db.requests[locked]["result"] == crawl_worker.SOURCE_LOCKED


def test_a_start_that_raises_stores_no_error_text_and_the_next_request_is_served(fake, caplog):
    caplog.set_level(logging.INFO)
    secret = "password=hunter2-hunter2"
    first, second = fake.db.add_source("First"), fake.db.add_source("Second")

    def boom(source):
        if source["id"] == first:
            raise psycopg2.OperationalError(f"could not connect: {secret}")
        return fake.orch.new_run(), True

    fake.orch.crawl = boom
    failed, served = fake.db.queue(first), fake.db.queue(second)
    assert _serve(fake) == 2
    assert fake.db.requests[failed]["result"] == crawl_worker.START_FAILED
    assert fake.db.requests[failed]["status"] == "failed"
    assert fake.db.requests[served]["run_id"] in fake.db.runs
    errors = _messages(caplog, logging.ERROR)
    assert len(errors) == 1 and "OperationalError" in errors[0] and "hunter2" not in errors[0]


def test_requests_are_served_oldest_first(fake):
    names = ["One", "Two", "Three"]
    ids = [fake.db.add_source(n) for n in names]
    for source_id in reversed(ids):
        fake.db.queue(source_id)
    _serve(fake)
    assert fake.orch.events == [("crawl", s) for s in reversed(ids)]


def test_a_request_left_running_without_a_run_by_an_earlier_program_is_queued_again(fake, caplog):
    """A program killed between the claim and the start leaves the row running with no run."""
    caplog.set_level(logging.INFO)
    theirs = fake.db.queue(fake.db.add_source("Theirs"), status="running", picked_at=_now(),
                           picked_by=OTHER)
    mine = fake.db.queue(fake.db.add_source("Mine"), status="running", picked_at=_now(),
                         picked_by=fake.worker.holder)
    _serve(fake)
    assert fake.db.requests[theirs]["picked_by"] == fake.worker.holder
    assert fake.db.requests[theirs]["run_id"] in fake.db.runs
    assert fake.db.requests[mine]["run_id"] is None, "this process's own claim is left alone"
    assert any("queued again" in m for m in _messages(caplog, logging.WARNING))


def test_the_request_holder_is_the_lease_holder_plus_a_per_run_suffix(fake):
    lease_id = fake.orch._lease_holder.holder_id
    assert fake.worker.holder.startswith(lease_id)
    assert fake.worker.holder != lease_id
    other = crawl_worker.CrawlWorker(UNUSED_URL, orch=fake.orch, handle_signals=False)
    assert other.holder.startswith(lease_id) and other.holder != fake.worker.holder


def test_a_leftover_claim_with_the_lease_holder_id_or_an_old_suffix_is_queued_again(fake):
    """A restart that reuses host:pid:boot must not keep leftover running rows from the
    previous process; a still-in-progress claim of this run stays excluded."""
    lease_id = fake.orch._lease_holder.holder_id
    bare = fake.db.queue(fake.db.add_source("Bare"), status="running", picked_at=_now(),
                         picked_by=lease_id)
    previous = fake.db.queue(fake.db.add_source("Previous"), status="running", picked_at=_now(),
                             picked_by=lease_id + ":deadbeef")
    mine = fake.db.queue(fake.db.add_source("Mine"), status="running", picked_at=_now(),
                         picked_by=fake.worker.holder)
    _serve(fake)
    assert fake.db.requests[bare]["picked_by"] == fake.worker.holder
    assert fake.db.requests[bare]["run_id"] in fake.db.runs
    assert fake.db.requests[previous]["picked_by"] == fake.worker.holder
    assert fake.db.requests[previous]["run_id"] in fake.db.runs
    assert fake.db.requests[mine]["run_id"] is None, "this run's own claim is left alone"


def test_a_lost_lease_stops_claiming_the_rest_of_the_batch(fake):
    ids = [fake.db.queue(fake.db.add_source(f"S{n}")) for n in range(3)]

    def drop_after_first(source):
        fake.orch._lease_state = None
        return fake.orch.new_run(), True

    fake.orch.crawl = drop_after_first
    assert _serve(fake) == 1
    first, second, third = (fake.db.requests[i] for i in ids)
    assert first["status"] == "running" and first["run_id"] in fake.db.runs
    assert (second["status"], second["picked_by"]) == ("queued", None)
    assert (third["status"], third["picked_by"]) == ("queued", None)
    assert fake.orch.events == [("crawl", first["source_id"])]


def test_a_full_batch_is_followed_at_once_by_the_next(fake, monkeypatch):
    monkeypatch.setattr(crawl_worker, "REQUEST_POLL_SECONDS", 60.0)
    for n in range(crawl_worker.REQUEST_BATCH + 2):
        fake.db.queue(fake.db.add_source(f"S{n}"))
    started = time.monotonic()
    assert _run(fake, lambda: all(r["run_id"] for r in fake.db.requests.values())) == 0
    assert time.monotonic() - started < 10
    assert len(fake.orch.events) == crawl_worker.REQUEST_BATCH + 2 + 2  # + start and stop


def test_requests_wait_for_the_scheduler_lease(fake):
    fake.orch.gate.clear()
    request_id = fake.db.queue(fake.db.add_source())

    async def open_later():
        await asyncio.sleep(0.1)
        assert fake.db.executed == [], "no claim, settle or prune without the lease"
        fake.orch.gate.set()
        await _until(lambda: fake.db.requests[request_id]["run_id"] is not None)

    assert _run(fake, then=open_later) == 0
    assert fake.db.requests[request_id]["picked_by"] == fake.worker.holder


def test_finished_requests_are_pruned_hourly_and_open_ones_never(fake, monkeypatch):
    old, recent = _now() - timedelta(days=31), _now() - timedelta(days=29)
    source_id = fake.db.add_source()
    gone = fake.db.queue(source_id, status="done", picked_at=old, finished_at=old)
    kept = fake.db.queue(source_id, status="failed", picked_at=recent, finished_at=recent)
    asyncio.run(fake.worker.serve_requests_once(prune=True))
    assert gone not in fake.db.requests and kept in fake.db.requests
    pruned = [p for s, p in fake.db.executed if s is crawl_worker._PRUNE_SQL]
    assert pruned == [{"days": 30}] and crawl_worker.REQUEST_KEEP_DAYS == 30

    fake.db.executed.clear()
    assert _run(fake, lambda: fake.db.count(crawl_worker._CLAIM_SQL) >= 3) == 0
    assert fake.db.count(crawl_worker._PRUNE_SQL) == 1, "once at start, then hourly"


def test_a_missing_table_is_reported_once_and_looked_for_again(fake, caplog):
    caplog.set_level(logging.INFO)
    fake.db.fail(crawl_worker._SETTLE_SQL,
                 psycopg2.errors.UndefinedTable('relation "crawl_requests" does not exist'))
    request_id = fake.db.queue(fake.db.add_source())

    async def heal():
        await _until(lambda: fake.db.count(crawl_worker._SETTLE_SQL) >= 3)
        fake.db.heal(crawl_worker._SETTLE_SQL)
        await _until(lambda: fake.db.requests[request_id]["run_id"] is not None)

    assert _run(fake, then=heal) == 0
    errors = [m for m in _messages(caplog, logging.ERROR) if "crawl_requests" in m]
    assert len(errors) == 1 and "no crawl_requests table" in errors[0]
    assert any("crawl_requests table found" in m for m in _messages(caplog))


def test_failing_checks_back_off_say_error_at_the_cap_and_recover(fake, caplog):
    caplog.set_level(logging.INFO)
    fake.db.fail(crawl_worker._SETTLE_SQL, psycopg2.OperationalError("server closed"))
    request_id = fake.db.queue(fake.db.add_source())

    async def heal():
        await _until(lambda: fake.db.count(crawl_worker._SETTLE_SQL) >= 5)
        fake.db.heal(crawl_worker._SETTLE_SQL)
        await _until(lambda: fake.db.requests[request_id]["run_id"] is not None)

    assert _run(fake, then=heal) == 0
    assert len([m for m in _messages(caplog, logging.WARNING)
                if "crawl request check failed" in m]) == 1
    assert [m for m in _messages(caplog, logging.ERROR) if "keep failing" in m]
    assert any("work again after" in m for m in _messages(caplog))
    assert crawl_worker._retry_delay(1) == crawl_worker.REQUEST_POLL_SECONDS
    assert crawl_worker._retry_delay(10_000) == crawl_worker.REQUEST_RETRY_MAX_SECONDS


def test_a_request_update_that_fails_is_retried_with_the_next_check(fake, caplog):
    caplog.set_level(logging.INFO)
    fake.db.fail(crawl_worker._ATTACH_SQL, psycopg2.OperationalError("server closed"), once=True)
    request_id = fake.db.queue(fake.db.add_source())
    _serve(fake)
    row = fake.db.requests[request_id]
    assert row["status"] == "running" and row["run_id"] is None
    assert any("not updated" in m for m in _messages(caplog, logging.WARNING))
    _serve(fake)
    assert row["run_id"] in fake.db.runs and len(fake.orch.events) == 1, "never started twice"
    assert fake.worker._pending == {}


# --- check 4: stop --------------------------------------------------------------------------


def test_a_stop_lets_the_request_being_started_finish_then_stops_the_orchestrator(fake):
    release = asyncio.Event()

    async def slow(source):
        await release.wait()
        return fake.orch.new_run(), True

    fake.orch.crawl = slow
    request_id = fake.db.queue(fake.db.add_source())

    async def scenario():
        task = asyncio.ensure_future(fake.worker.run())
        await _until(lambda: len(fake.orch.events) == 2)  # start, then the crawl being started
        fake.worker.request_stop()
        await asyncio.sleep(0.1)
        assert "stop" not in fake.orch.events, "the request being started is let finish"
        claims = fake.db.count(crawl_worker._CLAIM_SQL)
        release.set()
        code = await asyncio.wait_for(task, 10)
        assert fake.db.count(crawl_worker._CLAIM_SQL) == claims, "nothing new after the stop"
        return code

    assert asyncio.run(scenario()) == 0
    assert fake.orch.events[-1] == "stop"
    assert fake.db.requests[request_id]["run_id"] in fake.db.runs
    after = [s for s, _p in fake.db.executed[fake.orch.stopped_at:]]
    assert crawl_worker._SETTLE_SQL in after, "the stopped runs' requests are settled"
    assert crawl_worker._REQUEUE_SQL not in after and crawl_worker._CLAIM_SQL not in after
    assert fake.notes[-1] == "STOPPING=1" and fake.closed_idle == [True]


def test_a_request_start_that_hangs_is_cut_off_after_the_drain_time(fake, monkeypatch, caplog):
    monkeypatch.setattr(crawl_worker, "REQUEST_DRAIN_SECONDS", 0.1)
    caplog.set_level(logging.INFO)
    cancelled = []

    async def hang(source):
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    fake.orch.crawl = hang
    request_id = fake.db.queue(fake.db.add_source())
    started = time.monotonic()
    assert _run(fake, lambda: len(fake.orch.events) == 2) == 0
    assert time.monotonic() - started < 5
    assert cancelled == [True] and fake.orch.events[-1] == "stop"
    row = fake.db.requests[request_id]
    assert (row["status"], row["picked_by"], row["run_id"]) == ("running", fake.worker.holder, None)
    assert any("still being started" in m for m in _messages(caplog, logging.WARNING))


def test_a_second_stop_is_only_logged(fake, caplog):
    caplog.set_level(logging.INFO)

    async def twice():
        fake.worker.request_stop(signal.SIGTERM)

    assert _run(fake, then=twice) == 0
    lines = _messages(caplog)
    assert sum("SIGTERM: stopping" in m for m in lines) == 1
    assert sum("already stopping" in m for m in lines) == 1
    assert fake.orch.events.count("stop") == 1


def test_a_failed_final_settle_still_exits_0(fake, caplog):
    caplog.set_level(logging.INFO)

    async def break_db():
        fake.db.connect_error = psycopg2.OperationalError("gone")

    assert _run(fake, then=break_db) == 0
    assert any("not settled" in m for m in _messages(caplog, logging.WARNING))


def test_stop_handlers_fall_back_to_signal_handlers_and_are_put_back(monkeypatch):
    calls = []

    class NoLoopHandlers:
        def add_signal_handler(self, *args):
            raise NotImplementedError

        def call_soon_threadsafe(self, fn, *args):
            calls.append(args)

    before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    restore = crawl_worker.install_stop_handlers(NoLoopHandlers(), lambda signum: None)
    try:
        handler = signal.getsignal(signal.SIGTERM)
        assert handler is not before[signal.SIGTERM]
        handler(signal.SIGTERM, None)
        assert calls == [(signal.SIGTERM,)]
    finally:
        restore()
    assert {s: signal.getsignal(s) for s in before} == before


def test_stop_handlers_use_the_loops_own_where_it_has_them():
    added, removed = [], []

    class LoopHandlers:
        def add_signal_handler(self, signum, fn, *args):
            added.append((signum, args))

        def remove_signal_handler(self, signum):
            removed.append(signum)

    before = signal.getsignal(signal.SIGTERM)
    restore = crawl_worker.install_stop_handlers(LoopHandlers(), lambda signum: None)
    assert signal.getsignal(signal.SIGTERM) is before
    restore()
    assert added == [(signal.SIGTERM, (signal.SIGTERM,)), (signal.SIGINT, (signal.SIGINT,))]
    assert sorted(removed) == sorted([signal.SIGTERM, signal.SIGINT])


_SIGNAL_SCRIPT = r"""
import asyncio, os, signal, sys
from types import SimpleNamespace
import crawl_worker

MODE = os.environ["WORKER_TEST_MODE"]


class Orch:
    def __init__(self):
        self.running = False
        self._tasks = set()
        self._lease_state = "held"
        self._lease_holder = SimpleNamespace(holder_id="child:1:-")
        self._scheduler_task = self._recovery_task = self._lease_task = None
        self._daily_task = None

    def _get_db_conn(self, retries=3, timeout=10):
        raise RuntimeError("no database in this test")

    async def _wait_for_lease(self):
        await asyncio.Event().wait()

    async def start(self):
        self.running = True
        print("READY", flush=True)
        if MODE == "raise":
            asyncio.get_running_loop().call_later(0.2, signal.raise_signal, signal.SIGTERM)

    async def stop(self):
        print("STOP", flush=True)
        self.running = False
        if MODE == "raise":
            signal.raise_signal(signal.SIGINT)
        await asyncio.sleep(0.2)


crawl_worker._build_orchestrator = lambda db_url: Orch()
code = crawl_worker.main()
print("EXIT=%d" % code, flush=True)
sys.exit(code)
"""

_SIGNAL_ENV = {"AIDJOBS_PROCESS_ROLE": "crawler", "AIDJOBS_DB_URL": UNUSED_URL}


def test_sigterm_then_sigint_stop_the_program_once_with_exit_0():
    """Works on Windows too: signal.raise_signal reaches the handlers the program installs."""
    done = _child(_SIGNAL_SCRIPT, {**_SIGNAL_ENV, "WORKER_TEST_MODE": "raise"})
    assert done.returncode == 0, done.stderr[-3000:]
    assert done.stdout.split() == ["READY", "STOP", "EXIT=0"]
    assert "SIGTERM: stopping" in done.stderr
    assert "SIGINT again: already stopping" in done.stderr
    assert "crawl program stopped (exit 0)" in done.stderr


@pytest.mark.skipif(os.name != "posix", reason="a catchable SIGTERM from outside is POSIX only")
def test_a_sigterm_from_the_service_manager_stops_the_program_with_exit_0():
    base = {k: os.environ[k] for k in _KEPT_ENV if k in os.environ}
    base.update(PYTHONIOENCODING="utf-8", WORKER_TEST_MODE="wait", **_SIGNAL_ENV)
    script = "import dotenv\ndotenv.load_dotenv = lambda *args, **kwargs: False\n" + _SIGNAL_SCRIPT
    proc = subprocess.Popen([sys.executable, "-c", script], cwd=BACKEND_DIR, env=base,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "READY"
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, err[-3000:]
    assert out.split() == ["STOP", "EXIT=0"]
    assert "SIGTERM: stopping" in err


# --- check 3: heartbeat ---------------------------------------------------------------------


def test_only_the_installed_unit_watches_its_repository_file(tmp_path):
    cgroup = tmp_path / "cgroup"
    cgroup.write_text("0::/system.slice/aidjobs-crawler.service\n", encoding="utf-8")
    watched = crawl_worker.installed_unit_file(cgroup)
    assert watched == REPO / "infra" / "lightsail" / "aidjobs-crawler.service"
    for other in ("0::/user.slice/user-1000.slice/session-3.scope\n",
                  "0::/system.slice/aidjobs-backend.service\n", ""):
        cgroup.write_text(other, encoding="utf-8")
        assert crawl_worker.installed_unit_file(cgroup) is None
    assert crawl_worker.installed_unit_file(tmp_path / "missing") is None


def test_main_hands_the_installed_unit_file_to_the_program(monkeypatch, tmp_path):
    made = []

    class Worker:
        def __init__(self, db_url, **kwargs):
            made.append(kwargs)

        async def run(self):
            return 0

    monkeypatch.setattr(crawl_worker, "load_dotenv", lambda: None)
    monkeypatch.setattr(crawl_worker.log_safety, "install", lambda: None)
    monkeypatch.setattr(crawl_worker.log_safety, "refresh_secrets", lambda: None)
    monkeypatch.setattr(db_connect, "install", lambda: None)
    monkeypatch.setattr(crawl_worker, "program_settings", lambda: UNUSED_URL)
    monkeypatch.setattr(crawl_worker, "installed_unit_file", lambda: tmp_path)
    monkeypatch.setattr(crawl_worker, "CrawlWorker", Worker)
    assert crawl_worker.main() == 0
    assert made == [{"unit_file": tmp_path}]


def test_the_program_stops_cleanly_once_its_unit_file_is_gone(fake, tmp_path):
    unit = tmp_path / "aidjobs-crawler.service"
    unit.write_text("[Unit]\n", encoding="utf-8")
    fake.worker.unit_file = unit

    async def scenario():
        task = asyncio.ensure_future(fake.worker.run())
        await _until(lambda: fake.notes.count("WATCHDOG=1") >= 3)
        assert not task.done()
        unit.unlink()
        return await asyncio.wait_for(task, 5)

    assert asyncio.run(scenario()) == crawl_worker.EXIT_OK
    assert "stop" in fake.orch.events and fake.notes[-1] == "STOPPING=1"


def test_one_missing_read_of_the_unit_file_does_not_stop_the_program(fake, monkeypatch,
                                                                    tmp_path):
    fake.worker.unit_file = tmp_path / "aidjobs-crawler.service"
    reads = [True, False, True, False]
    seen = []

    def gone(path):
        seen.append(True)
        return reads.pop(0) if reads else False

    monkeypatch.setattr(crawl_worker, "_gone", gone)

    async def scenario():
        task = asyncio.ensure_future(fake.worker.run())
        await _until(lambda: len(seen) >= 6 or task.done())
        assert not task.done()
        monkeypatch.setattr(crawl_worker, "_gone", lambda path: seen.append(True) or True)
        before = len(seen)
        code = await asyncio.wait_for(task, 5)
        assert len(seen) - before == 2
        return code

    assert asyncio.run(scenario()) == crawl_worker.EXIT_OK


def test_a_manual_run_watches_no_unit_file(fake):
    assert fake.worker.unit_file is None


async def _fails():
    await asyncio.sleep(0.05)
    raise RuntimeError("scheduler bug")


@pytest.mark.parametrize("loop, says", [("scheduler", "scheduler task failed"),
                                        ("recovery", "recovery task ended"),
                                        ("lease", "scheduler lease task failed")])
def test_a_task_that_dies_ends_the_program_with_exit_1(fake, caplog, loop, says):
    caplog.set_level(logging.INFO)

    async def ends():
        await asyncio.sleep(0.05)

    fake.orch.loops[loop] = _fails if loop != "recovery" else ends
    assert asyncio.run(_wait_for_exit(fake)) == crawl_worker.EXIT_FAILED
    errors = _messages(caplog, logging.ERROR)
    assert any(says in m for m in errors), errors
    assert fake.orch.events[-1] == "stop", "the lease is still released"


async def _wait_for_exit(f):
    return await asyncio.wait_for(f.worker.run(), 10)


def test_a_lease_task_that_ends_because_there_is_no_table_is_not_a_failure(fake):
    async def no_table():
        return None

    fake.orch.loops["lease"] = no_table
    assert _run(fake, lambda: fake.notes.count("WATCHDOG=1") >= 10) == 0
    assert fake.worker.failure is None


def test_a_request_loop_that_dies_ends_the_program_with_exit_1(fake, caplog, monkeypatch):
    caplog.set_level(logging.INFO)

    async def broken():
        raise RuntimeError("consumer bug")

    monkeypatch.setattr(fake.worker, "request_loop", broken)
    assert asyncio.run(_wait_for_exit(fake)) == 1
    assert any("crawl request task failed" in m for m in _messages(caplog, logging.ERROR))


def test_the_heartbeat_pings_the_watchdog_and_logs_a_status_line(fake, caplog, monkeypatch):
    monkeypatch.setattr(crawl_worker, "HEARTBEAT_LOG_SECONDS", 0.03)
    caplog.set_level(logging.INFO)
    started = time.monotonic()
    # Eight watchdog pings can finish before 30 ms of wall time on Windows; wait for the
    # status interval as well so the "alive" line has a chance to be written.
    assert _run(fake, lambda: fake.notes.count("WATCHDOG=1") >= 8
                and time.monotonic() - started >= 0.05) == 0
    lines = [m for m in _messages(caplog) if "alive:" in m]
    assert lines, "a status line"
    assert "scheduler lease held" in lines[0] and "0 crawl(s) in flight" in lines[0]
    assert "0 crawl request(s) served" in lines[0]


def test_without_a_notify_socket_nothing_is_sent(monkeypatch):
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    assert crawl_worker.sd_notify("WATCHDOG=1") is False


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX") or os.name != "posix",
                    reason="systemd's notify socket is a Unix datagram socket")
def test_systemd_hears_ready_watchdog_and_stopping(monkeypatch, tmp_path):
    path = str(tmp_path / "notify.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(path)
        sock.settimeout(5)
        monkeypatch.setenv("NOTIFY_SOCKET", path)
        for message in ("READY=1", "WATCHDOG=1", "STOPPING=1"):
            assert crawl_worker.sd_notify(message) is True
            assert sock.recv(64) == message.encode()
    monkeypatch.setenv("NOTIFY_SOCKET", str(tmp_path / "nobody-listens.sock"))
    assert crawl_worker.sd_notify("WATCHDOG=1") is False
