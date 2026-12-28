"""S-5 against real PostgreSQL: the lease the alarm reads, the leftovers cleared when switching
back to role all, the enrich quiet-hour check in the web role and stale running requests.

Runs where tests/test_crawl_ownership.py runs, with its guards. In CI the code connects as
aidjobs_app with production's grants.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import psycopg2
import pytest
from fastapi import HTTPException

import crawl_worker
import orchestrator
from app import crawler_admin

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    TEST_URL,
    _add_source,
    _age,
    _lock,
    _orch,
    _runs,
    _sql,
    db,
    schema,
)

UNICEF = "https://jobs.unicef.org/en-us/listing/"


def _watch():
    from app import crawler_watch

    return crawler_watch


@pytest.fixture
def tables(db, monkeypatch):  # noqa: F811
    _sql("TRUNCATE crawl_requests, catalogue_signals, scheduler_lease")
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: TEST_URL)
    yield
    _sql("TRUNCATE crawl_requests, catalogue_signals, scheduler_lease")


def _lease(role="crawler", holder="crawl-host:9:boot", expired=False):
    offset = "- interval '10 minutes'" if expired else "+ interval '0 minutes'"
    _sql("INSERT INTO scheduler_lease (name, holder_id, holder_host, holder_pid, holder_role,"
         f" renewed_at, expires_at) VALUES ('crawl_scheduler', %s, 'crawl-host', 9, %s,"
         f" now() {offset}, now() {offset} + interval '4 minutes')", (holder, role))


def _request(source_id, kind="crawl", **fields):
    columns = ["source_id", "kind", "requested_by", *fields]
    values = [source_id, kind, "test-admin", *fields.values()]
    return _sql(
        f"INSERT INTO crawl_requests ({', '.join(columns)})"
        f" VALUES ({', '.join(['%s'] * len(values))}) RETURNING id::text", values)[0][0]


def _row(request_id):
    return _sql("SELECT status, result FROM crawl_requests WHERE id = %s", (request_id,))[0]


def _run(source_id, status="ok", message="Found 1 jobs", ago=0):
    return _sql(
        "INSERT INTO crawl_logs (source_id, ran_at, found, inserted, updated, skipped, status,"
        " message) VALUES (%s, now() - make_interval(secs => %s), 1, 0, 0, 0, %s, %s)"
        " RETURNING id::text", (source_id, ago, status, message))[0][0]


def _signal(changed=True, consumed_days=None):
    if consumed_days is None:
        return _sql("INSERT INTO catalogue_signals (origin, changed) VALUES ('crawl', %s)"
                    " RETURNING id::text", (changed,))[0][0]
    return _sql("INSERT INTO catalogue_signals (origin, changed, consumed_at, consumed_by)"
                " VALUES ('crawl', %s, now() - make_interval(days => %s), 'web:1')"
                " RETURNING id::text", (changed, consumed_days))[0][0]


def _holding_all():
    orch = _orch()
    assert orch._lease_claim_once(True, False)["state"] == orchestrator.LEASE_HELD
    orch.running = True
    orch._lease_state = orchestrator.LEASE_HELD
    return orch


# --- the lease the alarm reads --------------------------------------------------------------


def test_the_lease_is_read_as_the_alarm_and_the_deploy_need_it(tables, monkeypatch):
    watch = _watch()
    monkeypatch.setattr(watch, "_connect", lambda: psycopg2.connect(TEST_URL))
    assert watch.read_lease() == "none"
    _lease()
    assert watch.read_lease() == "crawler"
    assert watch.read_lease_holder() == ("crawler", "crawl-host:9:boot")
    _sql("DELETE FROM scheduler_lease")
    _lease(role="all")
    assert watch.read_lease() == "all"
    _sql("DELETE FROM scheduler_lease")
    _lease(expired=True)
    assert watch.read_lease() == "expired"
    _sql("ALTER TABLE scheduler_lease RENAME TO scheduler_lease_away")
    try:
        assert watch.read_lease() == "no_table"
    finally:
        _sql("ALTER TABLE scheduler_lease_away RENAME TO scheduler_lease")


# --- switching back to role all -------------------------------------------------------------


def test_role_all_clears_leftover_signals_and_requests(tables):
    watch = _watch()
    orch = _holding_all()
    now = datetime.now(timezone.utc)
    pending = [_signal() for _ in range(3)]
    old = _signal(consumed_days=8)
    recent = _signal(consumed_days=1)

    queued = _request(_add_source("Queued")["id"])
    half = _request(_add_source("Half")["id"], status="running", picked_at=now,
                    picked_by="old:1:b")
    ended_source = _add_source("Ended")["id"]
    ended = _request(ended_source, status="running", picked_at=now, picked_by="old:1:b",
                     run_id=_run(ended_source))
    live_source = _add_source("Live")["id"]
    live_run = _run(live_source, status="running", message="queued")
    live = _request(live_source, status="running", picked_at=now, picked_by="old:1:b",
                    run_id=live_run)
    history_source = _add_source("History")["id"]
    month_ago = now - timedelta(days=31)
    _request(history_source, status="done", picked_at=month_ago, finished_at=month_ago)

    result = watch.clear_leftovers_once(orch)

    assert result["signals"] == 3 and result["signals_pruned"] == 1
    assert sorted(str(s.id) for s in result["claimed"]) == sorted(pending)
    assert result["settled"] == 1 and result["cancelled"] == 3
    assert result["requests_pruned"] == 1
    rows = dict(_sql("SELECT id::text, consumed_by FROM catalogue_signals"))
    assert old not in rows and rows[recent] == "web:1"
    for signal_id in pending:
        assert rows[signal_id].startswith("role-all:")
    assert _row(queued) == ("cancelled", watch.LEFTOVER_REQUEST)
    assert _row(half) == ("cancelled", watch.LEFTOVER_REQUEST)
    assert _row(live) == ("cancelled", watch.LEFTOVER_REQUEST)
    assert _row(ended) == ("done", "ok: Found 1 jobs")
    assert _runs(live_source)[0][1] == "running", "the run itself is left to recovery"
    again = watch.clear_leftovers_once(orch)
    assert not any(again.values())


def test_more_than_one_batch_of_leftover_signals_is_cleared(tables):
    from app import catalogue_rebuild

    orch = _holding_all()
    count = catalogue_rebuild.SIGNAL_BATCH + 5
    _sql("INSERT INTO catalogue_signals (origin, changed)"
         " SELECT 'crawl', false FROM generate_series(1, %s)", (count,))
    assert _watch().clear_leftovers_once(orch)["signals"] == count
    assert _sql("SELECT count(*) FROM catalogue_signals WHERE consumed_at IS NULL") == [(0,)]


def test_nothing_is_cleared_while_another_process_holds_the_lease(tables):
    orch = _orch()
    _lease()
    _signal()
    queued = _request(_add_source("Waiting")["id"])
    assert _watch().clear_leftovers_once(orch) == {}
    assert _row(queued)[0] == "queued"
    assert _sql("SELECT count(*) FROM catalogue_signals WHERE consumed_at IS NULL") == [(1,)]


@pytest.mark.parametrize("case", ["other_all_holder", "own_holder_as_crawler", "own_expired"])
def test_only_this_holders_live_role_all_lease_may_clear(tables, case):
    orch = _orch()
    own = orch._lease_holder.holder_id
    if case == "other_all_holder":
        _lease(role="all", holder="other-host:7:boot")
    elif case == "own_holder_as_crawler":
        _lease(role="crawler", holder=own)
    else:
        _lease(role="all", holder=own, expired=True)
    _signal()
    queued = _request(_add_source("Waiting")["id"])
    assert _watch().clear_leftovers_once(orch) == {}
    assert _row(queued)[0] == "queued"
    assert _sql("SELECT count(*) FROM catalogue_signals WHERE consumed_at IS NULL") == [(1,)]


def test_clear_leftovers_applies_the_signals_after_they_are_committed(tables, monkeypatch):
    from app import catalogue_rebuild

    orch = _holding_all()
    pending = _signal()
    applied = []

    def apply(signals, loop=None):
        consumed = _sql("SELECT consumed_at IS NOT NULL FROM catalogue_signals WHERE id = %s",
                        (pending,))
        applied.append(([str(s.id) for s in signals], consumed))

    monkeypatch.setattr(catalogue_rebuild, "apply_catalogue_signals", apply)
    asyncio.run(_watch().clear_leftovers(orch))
    assert applied == [([pending], [(True,)])]


# --- enrich in the web role -----------------------------------------------------------------


def _enrich(source_id):
    request = crawler_admin.RunSourceRequest(source_id=source_id)
    return asyncio.run(crawler_admin.enrich_blank_descriptions(request, admin="test-admin"))


def test_enrich_in_the_web_role_is_refused_in_the_quiet_hour(tables, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    source = _add_source("UNICEF", url=UNICEF)
    _run(source["id"], ago=300)
    with pytest.raises(HTTPException) as refused:
        _enrich(source["id"])
    assert (refused.value.status_code, refused.value.detail) == (409, crawler_admin.ENRICH_QUIET)
    assert _sql("SELECT count(*) FROM crawl_requests") == [(0,)]
    assert _lock(source["id"]) is None


def test_enrich_in_the_web_role_is_queued_after_the_quiet_hour(tables, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    source = _add_source("UNICEF", url=UNICEF)
    _run(source["id"], ago=2 * 3600)
    _run(source["id"], status="interrupted", message=orchestrator.NO_SLOT_MESSAGE, ago=60)
    assert _enrich(source["id"])["data"]["queued"] is True


def test_enrich_in_the_web_role_with_a_live_lock_is_queued_as_role_all_would_join(
    tables, monkeypatch
):
    source = _add_source("UNICEF", url=UNICEF)
    _run(source["id"], ago=300)
    assert _orch()._begin(source["id"], False)[1]
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    assert crawler_admin.enrich_quiet_now(source["id"]) is False


# --- stale running requests -----------------------------------------------------------------


def test_a_request_whose_crawler_died_mid_crawl_is_settled_after_recovery(tables, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    source = _add_source("Crashed")
    dead = _orch()
    run_id, started = dead._begin(source["id"], False)
    assert started
    request_id = _request(source["id"], status="running", picked_at=datetime.now(timezone.utc),
                          picked_by="dead-host:5:boot:abc", run_id=str(run_id))
    orch = _orch()
    orch._lease_state = orchestrator.LEASE_HELD
    worker = crawl_worker.CrawlWorker(TEST_URL, orch=orch, handle_signals=False)

    asyncio.run(worker._settle(prune=False, requeue=True))
    assert _row(request_id)[0] == "running", "a live lock is still respected"

    _age(source["id"], int(orch.lock_lifetime.total_seconds()) + 60)
    assert orch._recover_once()["expired_locks"] == 1
    asyncio.run(worker._settle(prune=False, requeue=True))
    status, result = _row(request_id)
    assert status == "failed" and result.startswith("fail: ")
    assert _lock(source["id"]) is None
