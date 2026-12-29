"""S-4 against real PostgreSQL: the crawl program's requests, its lease and its stop.

Runs where tests/test_crawl_ownership.py runs, in the same pytest process and with the same
guards, imported from it: only a local database whose name ends in _test, no production variable,
Python sockets to loopback only, and every psycopg2 connection checked. In CI the code connects as
aidjobs_app with only the grants in infra/roles/02_grants.sql, so the UPDATE and DELETE on
crawl_requests this program uses are proven granted here.

Acceptance checks (tech-debt close-out plan, S-4):
2. Two programs never claim the same request (FOR UPDATE SKIP LOCKED); every state the program
   writes passes the table's CHECKs; a served request carries its run and follows its outcome,
   and the crawl it started hands its change to the website as a catalogue signal (S-3).
4. A stop interrupts the running crawl, settles its request and releases the scheduler lease;
   on Linux a real SIGTERM does the same and the program exits 0.
"""
import asyncio
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import pytest

import crawl_worker
import orchestrator

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    TEST_URL,
    _add_source,
    _lock,
    _ok,
    _orch,
    _runs,
    _sql,
    db,
    schema,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
UNICEF = "https://jobs.unicef.org/en-us/listing/"


@pytest.fixture
def crawler(db, monkeypatch):  # noqa: F811
    """Role crawler, empty request, signal and lease tables, quick polls."""
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    monkeypatch.setattr(crawl_worker, "REQUEST_POLL_SECONDS", 0.05)
    monkeypatch.setattr(crawl_worker, "HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(crawl_worker, "sd_notify", lambda message: False)
    _sql("TRUNCATE crawl_requests, catalogue_signals, scheduler_lease")
    yield


def _worker(orch=None):
    orch = orch or _orch()
    # Direct serve_requests_once does not start the lease loop; production waits first.
    # Mark the lease held so the in-batch recheck allows claims. start() resets this.
    if orch._lease_state is None:
        orch._lease_state = orchestrator.LEASE_HELD
    return crawl_worker.CrawlWorker(TEST_URL, orch=orch, handle_signals=False)


def _queue(source_id, kind="crawl", **fields):
    columns = ["source_id", "kind", "requested_by", *fields]
    values = [source_id, kind, "test-admin", *fields.values()]
    row = _sql(
        f"INSERT INTO crawl_requests ({', '.join(columns)})"
        f" VALUES ({', '.join(['%s'] * len(values))}) RETURNING id::text",
        values,
    )
    return row[0][0]


def _request(request_id):
    rows = _sql(
        "SELECT status, picked_by, run_id::text, result, picked_at IS NOT NULL,"
        " finished_at IS NOT NULL FROM crawl_requests WHERE id = %s",
        (request_id,),
    )
    return rows[0] if rows else None


def _signals():
    return _sql("SELECT origin, source_id::text, run_id::text, changed FROM catalogue_signals"
                " ORDER BY created_at, id")


def _lease():
    return _sql("SELECT holder_id, holder_role FROM scheduler_lease")


async def _until(check, timeout=20.0):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError("the expected state was not reached")
        await asyncio.sleep(0.05)


def _settle(worker, requeue=True, prune=False):
    return asyncio.run(worker._settle(prune=prune, requeue=requeue))


# --- check 2: claims ------------------------------------------------------------------------


def test_two_programs_never_claim_the_same_request(crawler):
    first, second = (_queue(_add_source(name)["id"]) for name in ("One", "Two"))
    a, b = psycopg2.connect(TEST_URL), psycopg2.connect(TEST_URL)
    try:
        with a.cursor() as ca, b.cursor() as cb:
            ca.execute(crawl_worker._TIMEOUTS_SQL)
            cb.execute(crawl_worker._TIMEOUTS_SQL)
            ca.execute(crawl_worker._CLAIM_SQL, {"picked_by": "host-a:1:-"})
            taken_a = ca.fetchone()
            # A's transaction still holds its row: B skips it instead of waiting.
            started = time.monotonic()
            cb.execute(crawl_worker._CLAIM_SQL, {"picked_by": "host-b:2:-"})
            taken_b = cb.fetchone()
            assert time.monotonic() - started < 2
            cb.execute(crawl_worker._CLAIM_SQL, {"picked_by": "host-b:2:-"})
            assert cb.fetchone() is None
        a.commit()
        b.commit()
    finally:
        a.close()
        b.close()
    assert taken_a[0] == first and taken_b[0] == second, "oldest first, each once"
    assert taken_a[2] == "crawl" and taken_a[3] == "test-admin"
    assert _request(first)[:2] == ("running", "host-a:1:-")
    assert _request(second)[:2] == ("running", "host-b:2:-")


# --- check 2: a request served end to end ---------------------------------------------------


def test_a_request_is_served_settled_and_its_change_signalled_to_the_website(crawler):
    source = _add_source("Served")
    request_id = _queue(source["id"])
    orch = _orch()

    async def crawl(src, run):
        return _ok(found=1)

    orch.crawl_source = crawl
    worker = _worker(orch)

    async def scenario():
        assert await worker.serve_requests_once(prune=True) == 1
        await asyncio.wait_for(asyncio.gather(*list(orch._tasks)), 30)
        await worker._settle(prune=False, requeue=True)

    asyncio.run(scenario())
    (run_id, status, message), = _runs(source["id"])
    assert (status, message) == ("ok", "Found 1 jobs")
    assert worker.holder.startswith(orch._lease_holder.holder_id)
    assert worker.holder != orch._lease_holder.holder_id
    assert _request(request_id) == ("done", worker.holder, run_id,
                                    "ok: Found 1 jobs", True, True)
    # Found one job it already had: nothing changed, as S-3's crawler role records it.
    assert _signals() == [("crawl", source["id"], run_id, False)]
    assert _lock(source["id"]) is None


def test_a_refused_request_is_closed_as_failed_within_the_tables_checks(crawler):
    deleted = _queue(_add_source("Deleted", status="deleted")["id"])
    pending = _queue(_add_source("Pending", status="pending_validation")["id"])
    worker = _worker()
    assert asyncio.run(worker.serve_requests_once()) == 2
    assert _request(deleted) == ("failed", worker.holder, None, crawl_worker.SOURCE_DELETED,
                                 True, True)
    assert _request(pending)[3] == crawl_worker.SOURCE_PENDING


def test_an_enrich_request_in_the_quiet_hour_fails_with_the_reason(crawler):
    source = _add_source("UNICEF", url=UNICEF)
    _sql("INSERT INTO crawl_logs (source_id, ran_at, found, inserted, updated, skipped, status,"
         " message) VALUES (%s, now() - interval '5 minutes', 1, 0, 0, 0, 'ok', 'Found 1 jobs')",
         (source["id"],))
    request_id = _queue(source["id"], kind="enrich")
    asyncio.run(_worker().serve_requests_once())
    assert _request(request_id)[0] == "failed"
    assert _request(request_id)[3] == crawl_worker.ENRICH_REFUSALS["quiet"]
    assert _lock(source["id"]) is None and len(_runs(source["id"])) == 1


def test_requests_left_by_a_killed_program_are_requeued_or_settled(crawler):
    lost_source, ended_source = _add_source("Lost"), _add_source("Ended")
    lost = _queue(lost_source["id"], status="running", picked_at=datetime.now(),
                  picked_by="old-host:9:boot")
    run_id = _sql(
        "INSERT INTO crawl_logs (source_id, ran_at, found, inserted, updated, skipped, status,"
        " message) VALUES (%s, now(), 0, 0, 0, 0, 'interrupted', %s) RETURNING id::text",
        (ended_source["id"], orchestrator.SHUTDOWN_MESSAGE),
    )[0][0]
    ended = _queue(ended_source["id"], status="running", picked_at=datetime.now(),
                   picked_by="old-host:9:boot", run_id=run_id)
    worker = _worker()
    _settle(worker)
    assert _request(lost)[:3] == ("queued", None, None)
    assert _request(lost)[4:] == (False, False)
    assert _request(ended) == ("failed", "old-host:9:boot", run_id,
                               f"interrupted: {orchestrator.SHUTDOWN_MESSAGE}", True, True)
    # This process's own claim without a run yet is never requeued, and the final settle at a
    # stop never requeues anything. A leftover whose picked_by is the lease holder id (no
    # suffix) or a previous suffix is queued again: a restart may reuse host:pid:boot.
    mine = _queue(_add_source("Mine")["id"], status="running", picked_at=datetime.now(),
                  picked_by=worker.holder)
    theirs = _queue(_add_source("Theirs")["id"], status="running", picked_at=datetime.now(),
                    picked_by="old-host:9:boot")
    bare = _queue(_add_source("Bare")["id"], status="running", picked_at=datetime.now(),
                  picked_by=worker.orch._lease_holder.holder_id)
    previous = _queue(_add_source("Previous")["id"], status="running", picked_at=datetime.now(),
                      picked_by=worker.orch._lease_holder.holder_id + ":deadbeef")
    assert worker.holder != worker.orch._lease_holder.holder_id
    _settle(worker, requeue=False)
    assert _request(theirs)[0] == "running"
    _settle(worker)
    assert _request(mine)[:2] == ("running", worker.holder)
    assert _request(theirs)[0] == "queued"
    assert _request(bare)[0] == "queued"
    assert _request(previous)[0] == "queued"


def test_only_old_finished_requests_are_pruned(crawler):
    source_id = _add_source("History")["id"]
    now = datetime.now(timezone.utc)
    old, recent = now - timedelta(days=31), now - timedelta(days=29)
    _queue(source_id, status="done", picked_at=old, finished_at=old)
    _queue(source_id, status="cancelled", finished_at=old)
    kept = _queue(source_id, status="failed", picked_at=recent, finished_at=recent)
    queued = _queue(source_id, kind="enrich")
    running = _queue(source_id, status="running", picked_at=old, picked_by="host:1:-",
                     run_id=None)
    _settle(_worker(), prune=True, requeue=False)
    left = {r[0] for r in _sql("SELECT id::text FROM crawl_requests")}
    assert left == {kept, queued, running}


# --- check 4: stop --------------------------------------------------------------------------


def test_a_stop_interrupts_the_crawl_settles_its_request_and_releases_the_lease(crawler):
    source = _add_source("Long crawl")
    request_id = _queue(source["id"])
    orch = _orch()

    async def idle():
        while orch.running:
            await asyncio.sleep(0.05)

    async def crawl_for_ever(src, run):
        await asyncio.sleep(3600)

    orch.scheduler_loop = idle  # no daily pass and no due crawls here; the lease is real
    orch.daily_loop = idle
    orch.crawl_source = crawl_for_ever
    worker = _worker(orch)

    async def scenario():
        task = asyncio.ensure_future(worker.run())
        await _until(lambda: _lease() and [r for r in _runs(source["id"]) if r[1] == "running"])
        assert _lease() == [(orch._lease_holder.holder_id, "crawler")]
        assert _request(request_id)[0] == "running"
        worker.request_stop()
        return await asyncio.wait_for(task, 60)

    assert asyncio.run(scenario()) == 0
    (run_id, status, message), = _runs(source["id"])
    assert (status, message) == ("interrupted", orchestrator.SHUTDOWN_MESSAGE)
    assert _request(request_id)[:4] == ("failed", worker.holder, run_id,
                                        f"interrupted: {orchestrator.SHUTDOWN_MESSAGE}")
    assert _lease() == [], "released, so the next start takes it at once"
    assert _lock(source["id"]) is None


_CHILD = r"""
import dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False
import asyncio, sys
import orchestrator


async def idle(self):
    while self.running:
        await asyncio.sleep(0.05)


orchestrator.CrawlerOrchestrator.scheduler_loop = idle  # no network: no due crawls, no pass
orchestrator.CrawlerOrchestrator.daily_loop = idle
import crawl_worker
sys.exit(crawl_worker.main())
"""


@pytest.mark.skipif(os.name != "posix", reason="a catchable SIGTERM from outside is POSIX only")
def test_a_real_sigterm_releases_the_lease_and_exits_0(crawler):
    env = {k: v for k, v in os.environ.items()
           if k not in ("AIDJOBS_DB_URL", "DATABASE_URL", "TEST_DATABASE_URL",
                        "TEST_ADMIN_DATABASE_URL")}
    env.update(AIDJOBS_PROCESS_ROLE="crawler", AIDJOBS_DB_URL=TEST_URL,
               PYTHONIOENCODING="utf-8")
    env.pop("NOTIFY_SOCKET", None)
    proc = subprocess.Popen([sys.executable, "-c", _CHILD], cwd=BACKEND_DIR, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 60
        while not _lease() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert _lease() and _lease()[0][1] == "crawler", proc.poll()
        proc.send_signal(signal.SIGTERM)
        _out, err = proc.communicate(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, err[-3000:]
    assert "SIGTERM: stopping" in err and "crawl program stopped (exit 0)" in err
    assert _lease() == []


def test_the_crawler_role_refuses_without_its_table_and_exits_3(crawler):
    """The orchestrator refuses to crawl as role crawler without catalogue_signals (S-3); the
    program then ends with exit 3 rather than idling."""
    _sql("ALTER TABLE catalogue_signals RENAME TO catalogue_signals_away")
    try:
        assert asyncio.run(_worker().run()) == crawl_worker.EXIT_NOT_STARTED
        assert _lease() == []
    finally:
        _sql("ALTER TABLE catalogue_signals_away RENAME TO catalogue_signals")


# --- C-6: the scheduler's due selection and wait ---------------------------------------------


def _schedule(rows):
    """Insert sources in one statement; rows are (name, status, seconds from now or None).
    Returns {name: id}."""
    inserted = _sql(
        """
        INSERT INTO sources (org_name, careers_url, source_type, status, org_type,
                             crawl_frequency_days, consecutive_failures, next_run_at)
        SELECT name, 'https://' || name || '.example.org/careers', 'html', status, 'ngo', 3, 0,
               NOW() + make_interval(secs => offset_s)
        FROM unnest(%s::text[], %s::text[], %s::float8[]) AS r(name, status, offset_s)
        RETURNING org_name, id::text
        """,
        ([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]),
    )
    return dict(inserted)


def test_c6_due_sources_are_ordered_and_limited_in_sql(db):  # noqa: F811
    ids = _schedule([
        ("recent", "active", -60),
        ("tie1", "active", -7200), ("tie2", "active", -7200), ("tie3", "active", -7200),
        ("new1", "active", None), ("new2", "active", None),
        ("old", "active", -86400),
        ("later", "active", 3600),
        ("paused", "paused", None),
        ("pending", "pending_validation", None),
        ("deleted", "deleted", -60),
    ])
    expected = (sorted([ids["new1"], ids["new2"]]) + [ids["old"]]
                + sorted(ids[f"tie{n}"] for n in (1, 2, 3)) + [ids["recent"]])
    orch = _orch()
    due = asyncio.run(orch.get_due_sources())
    assert [str(s["id"]) for s in due] == expected
    assert "priority_score" not in due[0]
    assert [str(s["id"]) for s in asyncio.run(orch.get_due_sources(limit=3))] == expected[:3]

    _schedule([(f"more{n}", "active", -30 + n) for n in range(20)])
    due = asyncio.run(orch.get_due_sources())
    assert len(due) == 20
    assert [str(s["id"]) for s in due[:len(expected)]] == expected


def _scheduler_waits(orch, monkeypatch, count):
    """Run the real scheduler_loop without its periodic tasks; return its waits."""
    async def nothing():
        return None

    for name in ("daily_pass_once", "paused_retry_once", "crawl_health_once",
                 "enrich_blank_due_once"):
        setattr(orch, name, nothing)
    waits = []
    real_sleep = asyncio.sleep

    async def sleep(seconds, *args, **kwargs):
        if asyncio.current_task() is not orch._scheduler_task:
            return await real_sleep(seconds, *args, **kwargs)
        waits.append(seconds)
        if len(waits) >= count:
            orch.running = False
        await real_sleep(0)

    async def scenario():
        monkeypatch.setattr(orchestrator.asyncio, "sleep", sleep)
        orch.running = True
        orch._scheduler_task = asyncio.ensure_future(orch.scheduler_loop())
        await asyncio.wait_for(orch._scheduler_task, 60)

    asyncio.run(scenario())
    return waits


def test_c6_the_scheduler_waits_for_the_next_due_source(db, monkeypatch):  # noqa: F811
    _schedule([("soon", "active", 120), ("paused", "paused", 20)])
    [wait] = _scheduler_waits(_orch(), monkeypatch, 1)
    assert 100 < wait <= 122


def test_c6_the_scheduler_drains_a_backlog_and_waits_on_a_locked_source(
    db, monkeypatch  # noqa: F811
):
    ids = _schedule([("locked", "active", None)]
                    + [(f"backlog{n:02d}", "active", -1000 + n) for n in range(22)])
    _sql("INSERT INTO crawl_locks (source_id, locked_at) VALUES (%s, NOW())", (ids["locked"],))
    orch = _orch()
    real_run = orch.run_source_with_lock
    real_round = orch.run_due_sources_once
    crawled = []

    async def run(src):
        if str(src["id"]) == ids["locked"]:
            return await real_run(src)
        crawled.append(str(src["id"]))
        return {"status": "ok", "crawl_run_id": "run", "started": True}

    async def round_once(wait=True):
        result = await real_round(wait)
        await asyncio.to_thread(
            _sql, "UPDATE sources SET next_run_at = NOW() + interval '1 day'"
                  " WHERE id = ANY(%s::uuid[])", (crawled,))
        return result

    orch.run_source_with_lock = run
    orch.run_due_sources_once = round_once
    waits = _scheduler_waits(orch, monkeypatch, 2)
    assert waits[0] == 0
    assert 290 < waits[1] <= 300
    assert crawled == [ids[f"backlog{n:02d}"] for n in range(22)]


def test_c6_a_backlog_behind_twenty_attempted_sources_waits(db, monkeypatch):  # noqa: F811
    ids = _schedule([(f"stuck{n:02d}", "active", -1000 + n) for n in range(21)])
    orch = _orch()
    attempted = []

    async def stays_due(src):
        attempted.append(str(src["id"]))
        return {"status": "ok", "crawl_run_id": "run", "started": True}

    orch.run_source_with_lock = stays_due
    assert _scheduler_waits(orch, monkeypatch, 1) == [300]
    assert attempted == [ids[f"stuck{n:02d}"] for n in range(20)]


def test_c6_an_attempted_source_does_not_set_the_next_wake(db, monkeypatch):  # noqa: F811
    _schedule([("attempted", "active", -10), ("other", "active", 200)])
    orch = _orch()

    async def due_again_soon(src):
        await asyncio.to_thread(
            _sql, "UPDATE sources SET next_run_at = NOW() + interval '30 seconds' WHERE id = %s",
            (src["id"],))
        return {"status": "ok", "crawl_run_id": "run", "started": True}

    orch.run_source_with_lock = due_again_soon
    [wait] = _scheduler_waits(orch, monkeypatch, 1)
    assert 170 < wait <= 202
