"""S-3 against real PostgreSQL: catalogue signals, crawl requests and the crawl status.

Runs where tests/test_crawl_ownership.py runs, in the same pytest process and with the same
guards, imported from it: only a local database whose name ends in _test, no production variable,
Python sockets to loopback only, and every psycopg2 connection checked. In CI the code connects as
aidjobs_app.

The three S-2 tables come from s2_safety_tables.sql: applied here while the file is held, or
already there once the S-2 promote has moved it to [active]. Tests of a database without them
drop them and put them back afterwards, so this file passes before and after that promote.

Acceptance checks (tech-debt close-out plan, S-3):
1. The crawler role writes signal rows (a changed flag plus expired ids).
2. The web role consumes them, once each, even with two consumers.
3. Admin crawl-now in the web role goes to crawl_requests; role all still crawls in process.
4. /crawl/status reads the database: real running slots (T3-08's wrong numbers).
5. Without the tables, role all behaves as before.
"""
import asyncio
import uuid
from pathlib import Path

import psycopg2
import psycopg2.errors
import pytest
from fastapi import HTTPException

import orchestrator
from app import catalogue_rebuild, crawler_admin, db_connect

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    ADMIN_URL,
    TEST_URL,
    _add_source,
    _age,
    _lock,
    _migrate_runner,
    _ok,
    _orch,
    _runs,
    _sql,
    db,
    schema,
)

MIGRATIONS = Path(__file__).resolve().parents[3] / "infra" / "migrations"
S2_TABLES = ("catalogue_signals", "crawl_requests", "scheduler_lease")


def _s2_file():
    for path in (MIGRATIONS / "s2_safety_tables.sql", MIGRATIONS / "held" / "s2_safety_tables.sql"):
        if path.exists():
            return path
    pytest.fail("s2_safety_tables.sql is neither [active] nor held")


def _s2_present():
    rows = _sql(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(%s)",
        (list(S2_TABLES),),
    )
    return sorted(r[0] for r in rows) == list(S2_TABLES)


def _drop_s2():
    _sql("DROP TABLE IF EXISTS public.crawl_requests, public.catalogue_signals,"
         " public.scheduler_lease")


def _apply_s2():
    _migrate_runner()._run_psql_file(ADMIN_URL, _s2_file())
    assert _s2_present()


@pytest.fixture
def s2(db, monkeypatch):  # noqa: F811
    """The three S-2 tables, empty."""
    had = _s2_present()
    if not had:
        _drop_s2()
        _apply_s2()
    _sql("TRUNCATE catalogue_signals, crawl_requests, scheduler_lease")
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    yield
    if had:
        _sql("TRUNCATE catalogue_signals, crawl_requests, scheduler_lease")
    else:
        _drop_s2()


@pytest.fixture
def no_s2(db, monkeypatch):  # noqa: F811
    """A database without the S-2 tables, as production is until the S-2 promote."""
    had = _s2_present()
    _drop_s2()
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    yield
    if had:
        _apply_s2()


@pytest.fixture
def admin_db(monkeypatch):
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: TEST_URL)


@pytest.fixture
def signal_db(monkeypatch):
    monkeypatch.setattr(catalogue_rebuild, "_signal_connect", lambda: psycopg2.connect(TEST_URL))


def _ids(n):
    return [str(uuid.uuid4()) for _ in range(n)]


def _expiring(orch, expired):
    """The real finish, then these ids as the jobs it expired. Expiry by absence itself is the
    ownership tests' subject; here only what happens to its ids afterwards matters."""
    real = orch._finish

    def finish(source_id, run_id, result, **kwargs):
        ok = real(source_id, run_id, result, **kwargs)
        result["expired_ids"] = list(expired)
        return ok

    orch._finish = finish
    return orch


def _signals():
    return _sql(
        "SELECT origin, source_id::text, run_id::text, changed, expired_ids::text[],"
        " updated_ids::text[], consumed_at IS NOT NULL, consumed_by"
        " FROM catalogue_signals ORDER BY created_at, id"
    )


def _requests():
    return _sql(
        "SELECT id::text, source_id::text, kind, status, requested_by FROM crawl_requests"
        " ORDER BY requested_at, id"
    )


# --- checks 1 and 2: signal rows ------------------------------------------------------------


def test_a_crawler_finish_writes_a_row_the_website_consumes_once(s2, signal_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    source = _add_source("Signals")
    created, expired = _ids(2), _ids(1)
    orch = _expiring(_orch(), expired)
    run_id, started = orch._begin(source["id"], False)
    assert started
    result = {**_ok(found=2, inserted=2), "created_ids": created, "updated_ids": [],
              "returned_ids": [], "unsuppressed_ids": []}
    assert asyncio.run(orch.finish_run(source, run_id, result)) is True
    assert [r[1] for r in _runs(source["id"])] == ["ok"]
    assert _signals() == [("crawl", source["id"], str(run_id), True, expired, created, False,
                           None)]

    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    signals = catalogue_rebuild.consume_catalogue_signals_once("web-host:7", prune=True)
    assert [(s.origin, s.changed, s.expired_ids, s.updated_ids) for s in signals] == [
        ("crawl", True, expired, created)
    ]
    assert catalogue_rebuild.consume_catalogue_signals_once("web-host:7", prune=False) == []
    assert [(r[6], r[7]) for r in _signals()] == [(True, "web-host:7")]


def test_a_signal_survives_its_source_being_deleted(s2):
    source = _add_source("Gone soon")
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor() as cur:
            catalogue_rebuild.write_catalogue_signal(
                cur, origin="crawl", changed=True, source_id=str(uuid.uuid4()),
                run_id=str(uuid.uuid4()), expired_ids=_ids(1),
            )
            catalogue_rebuild.write_catalogue_signal(
                cur, origin="daily_pass", changed=False, source_id=source["id"],
            )
        conn.commit()
    finally:
        conn.close()
    _sql("DELETE FROM sources WHERE id = %s", (source["id"],))
    rows = _signals()  # one transaction: the same created_at, so sort by origin
    assert sorted((r[0], r[1], r[2], r[3]) for r in rows) == [
        ("crawl", None, None, True), ("daily_pass", None, None, False)
    ]


def test_two_consumers_never_take_the_same_signal(s2):
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor() as cur:
            for _ in range(5):
                catalogue_rebuild.write_catalogue_signal(cur, origin="crawl", changed=False)
        conn.commit()
    finally:
        conn.close()
    first, second = psycopg2.connect(TEST_URL), psycopg2.connect(TEST_URL)
    try:
        with first.cursor() as a, second.cursor() as b:
            taken_a = catalogue_rebuild.claim_catalogue_signals(a, "web-a", limit=3)
            taken_b = catalogue_rebuild.claim_catalogue_signals(b, "web-b", limit=10)
        first.commit()
        second.commit()
    finally:
        first.close()
        second.close()
    assert len(taken_a) == 3 and len(taken_b) == 2
    assert not {s.id for s in taken_a} & {s.id for s in taken_b}
    assert sorted(r[7] for r in _signals()) == ["web-a"] * 3 + ["web-b"] * 2


def test_old_consumed_rows_are_pruned_and_pending_ones_kept(s2, signal_db):
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor() as cur:
            for _ in range(3):
                catalogue_rebuild.write_catalogue_signal(cur, origin="crawl", changed=False)
        conn.commit()
    finally:
        conn.close()
    _sql("UPDATE catalogue_signals SET consumed_at = now() - interval '8 days',"
         " consumed_by = 'old' WHERE id = (SELECT id FROM catalogue_signals LIMIT 1)")
    taken = catalogue_rebuild.consume_catalogue_signals_once("web", prune=True)
    assert len(taken) == 2
    assert _sql("SELECT count(*) FROM catalogue_signals")[0][0] == 2


def test_without_the_table_the_consumer_reports_it(no_s2, signal_db):
    with pytest.raises(psycopg2.errors.UndefinedTable):
        catalogue_rebuild.consume_catalogue_signals_once("web", prune=False)


def test_the_crawler_role_refuses_to_crawl_without_the_signal_table(no_s2, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch = _orch()
    assert orch._signal_table_state() is False
    asyncio.run(orch.start())
    assert not orch.running and orch._scheduler_task is None


# --- check 5: role all without the tables ---------------------------------------------------


def test_without_the_tables_role_all_finishes_exactly_as_before(no_s2, monkeypatch):
    from app import public_search_index, search_indexing

    calls = []
    monkeypatch.setattr(public_search_index, "drop_ids_or_schedule_rebuild",
                        lambda ids: calls.append(("drop", list(ids))))
    monkeypatch.setattr(catalogue_rebuild, "schedule_catalogue_rebuild",
                        lambda succeeded=True, loop=None, *, changed=True:
                        calls.append(("pass", changed)))
    monkeypatch.setattr(search_indexing, "schedule_notify_after_finish",
                        lambda **kw: calls.append(("notify",)))
    source = _add_source("All")
    expired = _ids(1)
    orch = _expiring(_orch(), expired)
    run_id, _started = orch._begin(source["id"], False)
    result = {**_ok(found=1), "created_ids": [], "updated_ids": [], "returned_ids": [],
              "unsuppressed_ids": []}
    assert asyncio.run(orch.finish_run(source, run_id, result)) is True
    assert calls == [("drop", expired), ("pass", True), ("notify",)]
    assert [r[1] for r in _runs(source["id"])] == ["ok"]


# --- check 3: crawl-now ---------------------------------------------------------------------


def _refuse_orchestrator(url):
    raise AssertionError("the web role must not crawl in its own process")


def test_crawl_now_in_the_web_role_queues_one_request(s2, admin_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    monkeypatch.setattr(crawler_admin, "get_orchestrator", _refuse_orchestrator)
    source = _add_source("Queued")
    request = crawler_admin.RunSourceRequest(source_id=source["id"])
    first = asyncio.run(crawler_admin.run_source(request, admin="test-admin"))
    (request_id, source_id, kind, status, by), = _requests()
    assert (source_id, kind, status, by) == (source["id"], "crawl", "queued", "test-admin")
    assert first == {
        "status": "ok",
        "message": "Crawl queued for Queued; the crawl program runs it",
        "data": {"crawl_run_id": None, "started": False, "queued": True,
                 "request_id": request_id},
    }
    again = asyncio.run(crawler_admin.run_source(request, admin="someone-else"))
    assert again["data"] == {"crawl_run_id": None, "started": False, "queued": True,
                             "request_id": request_id}
    assert again["message"] == "Crawl already queued for Queued"
    assert len(_requests()) == 1
    assert _runs(source["id"]) == [] and _lock(source["id"]) is None, "nothing crawled here"
    # Once that request is done, a new click queues a new one.
    _sql("UPDATE crawl_requests SET status = 'done', picked_at = now(), finished_at = now()")
    asyncio.run(crawler_admin.run_source(request, admin="test-admin"))
    assert [r[3] for r in _requests()] == ["done", "queued"]


def test_crawl_now_in_the_web_role_keeps_the_source_checks(s2, admin_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    monkeypatch.setattr(crawler_admin, "get_orchestrator", _refuse_orchestrator)
    for status in ("deleted", "pending_validation"):
        source = _add_source(f"Refused {status}", status=status)
        with pytest.raises(HTTPException) as refused:
            asyncio.run(crawler_admin.run_source(
                crawler_admin.RunSourceRequest(source_id=source["id"]), admin="test-admin"))
        assert refused.value.status_code == 409
    with pytest.raises(HTTPException) as missing:
        asyncio.run(crawler_admin.run_source(
            crawler_admin.RunSourceRequest(source_id=str(uuid.uuid4())), admin="test-admin"))
    assert missing.value.status_code == 404
    assert _requests() == []


def test_blank_description_enrich_in_the_web_role_is_queued_as_its_own_kind(
    s2, admin_db, monkeypatch
):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    monkeypatch.setattr(crawler_admin, "get_orchestrator", _refuse_orchestrator)
    source = _add_source("UNICEF", url="https://jobs.unicef.org/en-us/listing/")
    request = crawler_admin.RunSourceRequest(source_id=source["id"])
    asyncio.run(crawler_admin.run_source(request, admin="test-admin"))
    answer = asyncio.run(crawler_admin.enrich_blank_descriptions(request, admin="test-admin"))
    assert answer["data"]["queued"] is True
    assert sorted((r[2], r[3]) for r in _requests()) == [("crawl", "queued"),
                                                          ("enrich", "queued")]


def test_run_due_is_refused_in_the_web_role(s2, admin_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    monkeypatch.setattr(crawler_admin, "get_orchestrator", _refuse_orchestrator)
    _add_source("Due")
    with pytest.raises(HTTPException) as refused:
        asyncio.run(crawler_admin.run_due(admin="test-admin"))
    assert refused.value.status_code == 409
    assert refused.value.detail == crawler_admin.RUN_DUE_WEB


def test_crawl_now_in_the_web_role_without_the_table_says_so(no_s2, admin_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    monkeypatch.setattr(crawler_admin, "get_orchestrator", _refuse_orchestrator)
    source = _add_source("No table")
    with pytest.raises(HTTPException) as refused:
        asyncio.run(crawler_admin.run_source(
            crawler_admin.RunSourceRequest(source_id=source["id"]), admin="test-admin"))
    assert refused.value.status_code == 503
    assert refused.value.detail == crawler_admin.CRAWL_REQUESTS_MISSING


@pytest.mark.parametrize("tables", ["s2", "no_s2"])
def test_crawl_now_in_role_all_still_crawls_in_this_process(tables, request, admin_db,
                                                             monkeypatch):
    request.getfixturevalue(tables)
    source = _add_source("In process")

    async def scenario():
        orch = _orch()

        async def crawl(src, run):
            return _ok()

        orch.crawl_source = crawl
        monkeypatch.setattr(crawler_admin, "get_orchestrator", lambda url: orch)
        answer = await crawler_admin.run_source(
            crawler_admin.RunSourceRequest(source_id=source["id"]), admin="test-admin")
        await asyncio.wait_for(asyncio.gather(*list(orch._tasks)), 20)
        return answer

    answer = asyncio.run(scenario())
    assert answer["status"] == "ok" and answer["data"]["started"] is True
    assert "queued" not in answer["data"]
    assert [r[1] for r in _runs(source["id"])] == ["ok"]
    if tables == "s2":
        assert _requests() == []


# --- check 4: the crawl status from the database --------------------------------------------


def _status():
    return asyncio.run(crawler_admin.get_status(admin="test-admin"))["data"]


def test_the_crawl_status_counts_real_slots_from_the_database(s2, admin_db, monkeypatch):
    """T3-08: the old answer said 3 slots and 3 minus this process's free ones in flight, so a
    quiet server with one slot showed 2 crawls running and a web process could never know."""
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "1")
    monkeypatch.setattr(orchestrator, "_orchestrator", None)
    idle = _status()
    assert idle["pool"] == {"global_max": 1, "available": 1}
    assert (idle["in_flight"], idle["waiting_for_slot"], idle["locked"]) == (0, 0, 0)

    orch = _orch()
    first, second, stale = (_add_source(name) for name in ("One", "Two", "Stale"))
    for source in (first, second, stale):
        assert orch._begin(source["id"], False)[1]
    _age(stale["id"], 3600)  # a dead process's lock: past its lifetime, not a running crawl
    busy = _status()
    assert busy["pool"] == {"global_max": 1, "available": 0}
    assert (busy["in_flight"], busy["waiting_for_slot"], busy["locked"]) == (1, 1, 3)

    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "3")
    wider = _status()
    assert wider["pool"] == {"global_max": 3, "available": 1}
    assert (wider["in_flight"], wider["waiting_for_slot"]) == (2, 0)


def test_the_scheduler_state_comes_from_the_lease_row(s2, admin_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    monkeypatch.setattr(orchestrator, "_orchestrator", None)
    assert _status()["running"] is False
    assert _status()["scheduler"] == {"source": "none", "holder": None, "role": None,
                                      "expires_at": None}
    _sql(
        "INSERT INTO scheduler_lease (name, holder_id, holder_host, holder_pid, holder_role,"
        " expires_at) VALUES ('crawl_scheduler', 'crawl-host:9:boot', 'crawl-host', 9,"
        " 'crawler', now() + interval '4 minutes')"
    )
    live = _status()
    assert live["running"] is True
    assert live["scheduler"]["source"] == "lease"
    assert (live["scheduler"]["holder"], live["scheduler"]["role"]) == ("crawl-host:9:boot",
                                                                        "crawler")
    assert live["scheduler"]["expires_at"]
    _sql("UPDATE scheduler_lease SET renewed_at = now() - interval '10 minutes',"
         " expires_at = now() - interval '1 minute'")
    lapsed = _status()
    assert lapsed["running"] is False and lapsed["scheduler"]["source"] == "none"


def test_without_the_tables_role_all_reports_its_own_scheduler(no_s2, admin_db, monkeypatch):
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "1")
    here = type("Running", (), {"running": True})()
    monkeypatch.setattr(orchestrator, "_orchestrator", here)
    status = _status()
    assert status["running"] is True
    assert status["scheduler"]["source"] == "this_process"
    assert status["pool"] == {"global_max": 1, "available": 1}
    here.running = False
    assert _status()["running"] is False
    monkeypatch.setattr(orchestrator, "_orchestrator", None)
    assert _status()["running"] is False
    assert db_connect.process_role() == "all"
