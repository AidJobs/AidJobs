"""T-1 safety net: the scheduler's interval math and crawl order (orchestrator.py).

Pins today's behaviour so the process split and scheduler work (S-2..S-5, C-6..C-8) can move
this code without changing what it decides. The clock and the jitter are pinned; nothing here
opens a connection. The paused-source retry is PR #614's and is not pinned here.

S-2 adds the scheduler lease (the last section): a fake scheduler_lease table answers the lease
SQL as PostgreSQL would; tests/test_crawl_ownership.py runs the same SQL on PostgreSQL in CI.

C-6 removed the time-of-day reorder and added the wait between rounds (the final section);
tests/test_crawl_worker_db.py runs its SQL on PostgreSQL in CI.
"""
from __future__ import annotations

import asyncio
import logging
import time
import types
from datetime import datetime, timedelta, timezone

import psycopg2
import psycopg2.errors
import pytest

import orchestrator
from orchestrator import (
    MAX_SOURCES_PER_RUN,
    SCHEDULER_INTERVAL_SECONDS,
    CrawlerOrchestrator,
    _failed_result,
    _interrupted_result,
    _row_id,
    crawl_time_settings,
    overdue_hours,
)

NOW = datetime(2026, 12, 26, 12, 0, 0)
NOW_UTC = NOW.replace(tzinfo=timezone.utc)


class _Clock(datetime):
    """The module's datetime with utcnow/now pinned; arithmetic stays the real class's."""

    @classmethod
    def utcnow(cls):
        return NOW

    @classmethod
    def now(cls, tz=None):
        base = cls.utcnow()
        return base.replace(tzinfo=tz) if tz is not None else base


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(orchestrator, "datetime", _Clock)
    return _Clock


@pytest.fixture
def jitter(monkeypatch):
    """Jitter factor 1.0 unless a test sets another; records every call's bounds."""
    state = {"factor": 1.0, "calls": []}

    def uniform(low, high):
        state["calls"].append((low, high))
        return state["factor"]

    monkeypatch.setattr(orchestrator, "random", types.SimpleNamespace(uniform=uniform))
    return state


@pytest.fixture
def orch():
    instance = object.__new__(CrawlerOrchestrator)
    instance.db_url = "postgresql://unused"
    instance.health_score = lambda source_id: pytest.fail("health was looked up")
    return instance


def _days(orch, base, org_type, *, inserted=0, updated=0, failures=0, nochange=0, **kwargs):
    kwargs.setdefault("health", None)
    run_at = orch.compute_next_run(
        base, org_type, inserted, updated, failures, nochange, **kwargs
    )
    return (run_at - NOW) / timedelta(days=1)


# --- compute_next_run ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base, org_type, changes, expected",
    [
        (None, "ngo", 0, 1.0),
        (None, "academic", 4, 7.0),  # 1 to 4 changes leave the base alone
        (None, "academic", 5, 6.5),
        (None, "academic", 10, 6.0),
        (None, "academic", 20, 5.0),
        (None, "private", 20, 3.0),
        (None, "ngo", 5, 0.5),  # the 5-change band floors at half a day
        (None, "ngo", 10, 0.5),  # so does the 10-change band
        (None, "ngo", 20, 0.25),  # the 20-change band floors at a quarter day
        (None, "un", 20, 0.25),
        (None, "un", 10, 0.5),  # never raised above the base by a floor
        (2, "un", 5, 1.5),  # an explicit frequency is the base
    ],
)
def test_activity_bands_shorten_from_the_base(orch, clock, jitter, base, org_type, changes,
                                              expected):
    assert _days(orch, base, org_type, inserted=changes) == pytest.approx(expected)


def test_inserted_and_updated_both_count_as_changes(orch, clock, jitter):
    assert _days(orch, None, "academic", inserted=3, updated=2) == pytest.approx(6.5)


@pytest.mark.parametrize(
    "base, nochange, expected",
    [
        (None, 2, 1.0),
        (None, 3, 2.0),  # +1 day from the third unchanged crawl
        (None, 4, 2.0),
        (None, 5, 4.0),  # +3 days from the fifth
        (10, 3, 11.0),
        (10, 5, 13.0),
        (14, 3, 14.0),  # +1 is capped at 14 days
        (20, 5, 21.0),  # +3 is capped at 21 days
        (30, 3, 14.0),  # the cap also shortens a longer explicit base
        (30, 5, 21.0),
    ],
)
def test_unchanged_crawls_lengthen_up_to_a_cap(orch, clock, jitter, base, nochange, expected):
    assert _days(orch, base, "ngo", nochange=nochange) == pytest.approx(expected)


def test_unchanged_streak_is_ignored_when_this_crawl_changed_something(orch, clock, jitter):
    assert _days(orch, None, "ngo", inserted=1, nochange=9) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "failures, expected",
    [(1, 0.5), (2, 1.0), (3, 2.0), (4, 4.0), (5, 4.0), (12, 4.0)],
)
def test_failure_backoff_doubles_from_twelve_hours_and_stops_at_four_days(
    orch, clock, jitter, failures, expected
):
    # 6h * 2**min(failures, 4): the 7-day ceiling in the code is never reached.
    assert _days(orch, None, "un", failures=failures) == pytest.approx(expected)


def test_failure_backoff_never_shortens_a_longer_base(orch, clock, jitter):
    assert _days(orch, None, "academic", failures=4) == pytest.approx(7.0)
    assert _days(orch, None, "ngo", inserted=20, failures=1) == pytest.approx(0.5)


@pytest.mark.parametrize(
    "score, base, expected",
    [(49.9, None, 2.0), (50, None, 1.0), (10, 14, 14.0), (10, 20, 14.0)],
)
def test_low_health_adds_a_day_capped_at_fourteen(orch, clock, jitter, score, base, expected):
    health = {"score": score, "recommended_frequency_days": 99}
    assert _days(orch, base, "ngo", health=health) == pytest.approx(expected)


def test_low_health_is_applied_after_failure_backoff(orch, clock, jitter):
    health = {"score": 10, "recommended_frequency_days": 99}
    assert _days(orch, None, "ngo", failures=3, health=health) == pytest.approx(3.0)


@pytest.mark.parametrize(
    "health",
    [
        {"score": 90, "recommended_frequency_days": "soon"},
        {"recommended_frequency_days": 0.25},  # no score: the lengthen step is skipped
        {"score": "high"},
    ],
)
def test_a_malformed_health_reading_is_ignored_not_raised(orch, clock, jitter, health):
    expected = 0.25 if health.get("recommended_frequency_days") == 0.25 else 1.0
    assert _days(orch, None, "ngo", health=health) == pytest.approx(expected)


def test_health_is_looked_up_only_with_a_source_id(orch, clock, jitter):
    asked = []

    def health_score(source_id):
        asked.append(source_id)
        return {"score": 90, "recommended_frequency_days": 0.5}

    orch.health_score = health_score
    assert _days(orch, None, "ngo", source_id="src-7") == pytest.approx(0.5)
    assert asked == ["src-7"]
    assert _days(orch, None, "ngo") == pytest.approx(1.0)
    assert asked == ["src-7"]
    # A reading passed in is used as is, without a lookup.
    assert _days(orch, None, "ngo", source_id="src-8", health={"score": 60}) == 1.0
    assert asked == ["src-7"]


def test_jitter_is_fifteen_percent_either_way_and_scales_the_whole_interval(orch, clock, jitter):
    jitter["factor"] = 1.15
    assert _days(orch, None, "academic", failures=1) == pytest.approx(7.0 * 1.15)
    jitter["factor"] = 0.85
    assert _days(orch, None, "un") == pytest.approx(0.5 * 0.85)
    assert jitter["calls"] == [(0.85, 1.15), (0.85, 1.15)]


def test_next_run_is_naive_utc(orch, clock, jitter):
    run_at = orch.compute_next_run(None, "ngo", 0, 0, 0, 0, health=None)
    assert run_at.tzinfo is None
    assert run_at == NOW + timedelta(days=1)


# --- small helpers and settings --------------------------------------------------------------


def test_row_id_reads_a_tuple_a_mapping_or_nothing():
    assert _row_id(("run-1", 0)) == "run-1"
    assert _row_id({"id": "run-2", "x": 1}) == "run-2"
    assert _row_id(None) is None


def test_failed_and_interrupted_results_have_empty_counts():
    assert _failed_result("boom") == {
        "status": "fail", "message": "boom",
        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0}, "duration_ms": 0,
    }
    assert _interrupted_result("stop") == {
        "status": "interrupted", "message": "stop",
        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0}, "duration_ms": 0,
    }


def test_crawl_time_settings_defaults_and_fractional_minutes(monkeypatch):
    monkeypatch.delenv("CRAWL_TIME_LIMIT_MINUTES", raising=False)
    monkeypatch.delenv("CRAWL_LOCK_TTL_MINUTES", raising=False)
    assert crawl_time_settings() == (timedelta(minutes=15), timedelta(minutes=25))
    monkeypatch.setenv("CRAWL_TIME_LIMIT_MINUTES", "2.5")
    monkeypatch.setenv("CRAWL_LOCK_TTL_MINUTES", " 9 ")
    assert crawl_time_settings() == (timedelta(minutes=2.5), timedelta(minutes=9))


def test_overdue_hours_uses_the_aware_utc_clock(clock):
    assert overdue_hours(NOW_UTC - timedelta(hours=30)) == pytest.approx(30)
    assert overdue_hours(NOW_UTC + timedelta(hours=6)) == pytest.approx(-6)


def test_scheduler_cadence_constants():
    assert SCHEDULER_INTERVAL_SECONDS == 300
    assert MAX_SOURCES_PER_RUN == 20
    assert orchestrator.PERIODIC_TASKS_INTERVAL_SECONDS == 300
    assert orchestrator.REFUSAL_WAIT == timedelta(hours=24)
    assert orchestrator.EMPTY_FAILURE_STREAK == 3


# --- the scheduler lease (S-2) ---------------------------------------------------------------

DB_NOW = datetime(2026, 12, 27, 0, 0, 0, tzinfo=timezone.utc)
ME = orchestrator.LeaseHolder("web-1:4242:boot-a", "web-1", 4242, "boot-a", "all")
OTHER = orchestrator.LeaseHolder("web-2:77:boot-b", "web-2", 77, "boot-b", "all")
# The same host and boot as ME: a process of this host that may have crashed.
SIBLING = orchestrator.LeaseHolder("web-1:4100:boot-a", "web-1", 4100, "boot-a", "all")
TTL = timedelta(seconds=orchestrator.LEASE_TTL_SECONDS)


class _LeaseTable:
    """public.scheduler_lease and the database clock, answering the orchestrator's lease SQL
    with PostgreSQL's semantics (one row per name; times are the database's now())."""

    def __init__(self, *, exists=True):
        self.exists = exists
        self.now = DB_NOW
        self.row = None
        self.statements = []
        self.connects = []
        self.commits = 0
        self.rollbacks = 0
        self.closes = 0
        self.connect_error = None
        self.execute_error = None

    def put(self, holder, *, expires_in=TTL, acquired_ago=timedelta(minutes=10)):
        self.row = {
            "name": orchestrator.SCHEDULER_LEASE_NAME,
            "holder_id": holder.holder_id, "holder_host": holder.host,
            "holder_pid": holder.pid, "holder_boot_id": holder.boot_id,
            "holder_role": holder.role, "acquired_at": self.now - acquired_ago,
            "renewed_at": self.now, "expires_at": self.now + expires_in,
        }

    def _set_holder(self, params, acquired_at):
        self.row = {
            "name": params["name"], "holder_id": params["holder_id"],
            "holder_host": params["host"], "holder_pid": params["pid"],
            "holder_boot_id": params["boot_id"], "holder_role": params["role"],
            "acquired_at": acquired_at, "renewed_at": self.now,
            "expires_at": self.now + timedelta(seconds=params["ttl"]),
        }
        return [(self.row["expires_at"],)]

    def execute(self, sql, params):
        self.statements.append(sql)
        if self.execute_error is not None:
            raise self.execute_error
        if sql == orchestrator._LEASE_TIMEOUTS_SQL:
            return [], -1
        if sql == orchestrator._LEASE_TABLE_SQL:
            return [(self.exists,)], 1
        if not self.exists:
            raise psycopg2.errors.UndefinedTable('relation "scheduler_lease" does not exist')
        assert params["name"] == orchestrator.SCHEDULER_LEASE_NAME
        # Every time comes from the database: no client clock reaches the SQL.
        assert "now()" in sql or sql == orchestrator._LEASE_RELEASE_SQL
        assert not any(isinstance(v, datetime) for v in params.values())
        row = self.row
        if sql == orchestrator._LEASE_READ_SQL:
            if row is None:
                return [], 0
            return [(row["holder_id"], row["holder_host"], row["holder_pid"],
                     row["holder_boot_id"], row["holder_role"], row["expires_at"],
                     row["expires_at"] <= self.now)], 1
        if sql == orchestrator._LEASE_CLAIM_SQL:
            mine = row is not None and row["holder_id"] == params["holder_id"]
            if row is None or mine or row["expires_at"] <= self.now:
                result = self._set_holder(params, row["acquired_at"] if mine else self.now)
                return result, 1
            return [], 0
        if sql == orchestrator._LEASE_TAKE_DEAD_SQL:
            if row is not None and row["holder_id"] == params["dead_holder_id"]:
                return self._set_holder(params, self.now), 1
            return [], 0
        if sql == orchestrator._LEASE_RELEASE_SQL:
            if row is not None and row["holder_id"] == params["holder_id"]:
                self.row = None
                return [], 1
            return [], 0
        raise AssertionError(f"unexpected SQL: {sql}")

    def lease_sql(self):
        return [s for s in self.statements if s != orchestrator._LEASE_TIMEOUTS_SQL]


class _LeaseCursor:
    def __init__(self, table):
        self.table = table
        self._rows = []
        self.rowcount = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._rows, self.rowcount = self.table.execute(sql, params)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _LeaseConn:
    def __init__(self, table):
        self.table = table

    def cursor(self, *args, **kwargs):
        assert not args and not kwargs, "the lease reads tuples"
        return _LeaseCursor(self.table)

    def commit(self):
        self.table.commits += 1

    def rollback(self):
        self.table.rollbacks += 1

    def close(self):
        self.table.closes += 1


def _claim(table, holder=ME, *, check_table=False, held=False, alive=True):
    cur = _LeaseCursor(table)
    return orchestrator.claim_scheduler_lease(
        cur, holder, check_table=check_table, held=held, pid_alive=lambda pid: alive
    )


def test_a_first_claim_takes_the_free_lease_on_the_database_clock():
    table = _LeaseTable()
    outcome = _claim(table, check_table=True)
    assert outcome["state"] == orchestrator.LEASE_HELD
    assert outcome["expires_at"] == DB_NOW + TTL
    assert outcome["prior"] is None
    assert table.row["holder_id"] == ME.holder_id
    assert table.row["holder_role"] == "all"
    assert table.row["acquired_at"] == table.row["renewed_at"] == DB_NOW
    assert table.lease_sql() == [
        orchestrator._LEASE_TABLE_SQL, orchestrator._LEASE_READ_SQL,
        orchestrator._LEASE_CLAIM_SQL,
    ]


def test_a_renewal_is_one_statement_and_keeps_the_acquired_time():
    table = _LeaseTable()
    table.put(ME, expires_in=timedelta(seconds=30), acquired_ago=timedelta(hours=2))
    table.now = DB_NOW + timedelta(seconds=60)
    outcome = _claim(table, held=True)
    assert outcome["state"] == orchestrator.LEASE_HELD
    assert table.lease_sql() == [orchestrator._LEASE_CLAIM_SQL]
    assert table.row["acquired_at"] == DB_NOW - timedelta(hours=2)
    assert table.row["renewed_at"] == table.now
    assert table.row["expires_at"] == table.now + TTL


def test_a_lease_held_by_another_live_process_is_left_alone():
    table = _LeaseTable()
    table.put(OTHER)
    before = dict(table.row)
    outcome = _claim(table, check_table=True)
    assert outcome["state"] == orchestrator.LEASE_OTHER
    assert outcome["holder"]["holder_id"] == OTHER.holder_id
    assert outcome["holder"]["expires_at"] == before["expires_at"]
    assert outcome["holder"]["expired"] is False
    assert table.row == before


def test_an_expired_lease_is_taken_over_after_a_crash_elsewhere():
    table = _LeaseTable()
    table.put(OTHER, expires_in=timedelta(seconds=-1))
    outcome = _claim(table)
    assert outcome["state"] == orchestrator.LEASE_HELD
    assert outcome["prior"]["holder_id"] == OTHER.holder_id
    assert outcome["prior"]["expired"] is True
    assert table.row["holder_id"] == ME.holder_id
    assert table.row["acquired_at"] == DB_NOW  # a takeover starts a new tenure


def test_a_lease_expiring_exactly_now_counts_as_expired():
    table = _LeaseTable()
    table.put(OTHER, expires_in=timedelta(0))
    assert _claim(table)["state"] == orchestrator.LEASE_HELD


def test_skewed_client_clocks_cannot_take_a_live_lease():
    """Only the database's clock decides: a host whose clock runs a day ahead still waits."""
    table = _LeaseTable()
    table.put(OTHER, expires_in=timedelta(seconds=5))
    real = orchestrator.datetime

    class _Ahead(real):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz) + timedelta(days=1)

    orchestrator.datetime = _Ahead
    try:
        assert _claim(table)["state"] == orchestrator.LEASE_OTHER
    finally:
        orchestrator.datetime = real


def test_a_crashed_process_of_the_same_host_and_boot_is_taken_over_at_once():
    table = _LeaseTable()
    table.put(SIBLING)  # not expired: the process was killed seconds ago
    outcome = _claim(table, alive=False)
    assert outcome["state"] == orchestrator.LEASE_HELD
    assert outcome["took_over_dead"] is True
    assert outcome["prior"]["holder_id"] == SIBLING.holder_id
    assert table.row["holder_id"] == ME.holder_id
    assert table.lease_sql()[-1] == orchestrator._LEASE_TAKE_DEAD_SQL


@pytest.mark.parametrize("holder, alive", [
    (SIBLING, True),  # still running (for example still shutting down)
    (OTHER, False),  # another host: its processes cannot be seen from here
    (orchestrator.LeaseHolder("web-1:4100:boot-z", "web-1", 4100, "boot-z", "all"), False),
])
def test_a_holder_that_may_be_alive_is_never_taken_over_early(holder, alive):
    table = _LeaseTable()
    table.put(holder)
    assert _claim(table, alive=alive)["state"] == orchestrator.LEASE_OTHER
    assert orchestrator._LEASE_TAKE_DEAD_SQL not in table.statements
    assert table.row["holder_id"] == holder.holder_id


def test_without_a_boot_id_no_early_takeover_is_tried():
    me = ME._replace(boot_id="", holder_id="web-1:4242:-")
    table = _LeaseTable()
    table.put(SIBLING._replace(boot_id="", holder_id="web-1:4100:-"))
    assert _claim(table, me, alive=False)["state"] == orchestrator.LEASE_OTHER


def test_a_renewal_finds_the_lease_taken_by_another_process():
    table = _LeaseTable()
    table.put(OTHER)
    outcome = _claim(table, held=True)
    assert outcome["state"] == orchestrator.LEASE_OTHER
    assert outcome["holder"]["holder_id"] == OTHER.holder_id


def test_a_missing_table_is_found_with_one_catalogue_read_and_no_error():
    table = _LeaseTable(exists=False)
    assert _claim(table, check_table=True) == {"state": orchestrator.LEASE_NO_TABLE}
    assert table.lease_sql() == [orchestrator._LEASE_TABLE_SQL]


def test_release_deletes_only_this_processes_row():
    table = _LeaseTable()
    table.put(OTHER)
    assert orchestrator.release_scheduler_lease(_LeaseCursor(table), ME) is False
    assert table.row["holder_id"] == OTHER.holder_id
    table.put(ME)
    assert orchestrator.release_scheduler_lease(_LeaseCursor(table), ME) is True
    assert table.row is None


def test_the_lease_sql_uses_the_database_clock_and_names_its_table():
    for sql in (orchestrator._LEASE_CLAIM_SQL, orchestrator._LEASE_TAKE_DEAD_SQL):
        assert "now()" in sql and "%(ttl)s * interval '1 second'" in sql
    assert "lease.expires_at <= now()" in orchestrator._LEASE_CLAIM_SQL
    assert "lease.holder_id = EXCLUDED.holder_id" in orchestrator._LEASE_CLAIM_SQL
    assert "expires_at <= now() AS expired" in orchestrator._LEASE_READ_SQL
    assert orchestrator._LEASE_TABLE_SQL == (
        "SELECT to_regclass('public.scheduler_lease') IS NOT NULL"
    )
    assert "holder_id = %(holder_id)s" in orchestrator._LEASE_RELEASE_SQL
    assert "holder_id = %(dead_holder_id)s" in orchestrator._LEASE_TAKE_DEAD_SQL


def test_the_lease_timings_renew_well_inside_the_lifetime():
    assert orchestrator.SCHEDULER_LEASE_NAME == "crawl_scheduler"
    assert orchestrator.LEASE_ROLE == "all"
    assert orchestrator.LEASE_RENEW_SECONDS == 60
    assert orchestrator.LEASE_TTL_SECONDS == 240  # three missed renewals before it lapses
    assert orchestrator.LEASE_RETRY_MAX_SECONDS == 300


def test_the_holder_is_host_pid_and_boot_id(monkeypatch):
    monkeypatch.setattr(orchestrator, "socket",
                        types.SimpleNamespace(gethostname=lambda: "ip-172-26-0-5"))
    monkeypatch.setattr(orchestrator, "os", types.SimpleNamespace(getpid=lambda: 1234))
    monkeypatch.setattr(orchestrator, "_boot_id", lambda: "b00t")
    assert orchestrator.lease_holder() == orchestrator.LeaseHolder(
        "ip-172-26-0-5:1234:b00t", "ip-172-26-0-5", 1234, "b00t", "all"
    )
    monkeypatch.setattr(orchestrator, "_boot_id", lambda: "")
    assert orchestrator.lease_holder().holder_id == "ip-172-26-0-5:1234:-"


def test_the_boot_id_is_read_from_proc_or_left_blank(monkeypatch, tmp_path):
    boot = tmp_path / "boot_id"
    boot.write_text("  5f0c-boot \n", encoding="ascii")
    monkeypatch.setattr(orchestrator, "_BOOT_ID_FILE", boot)
    assert orchestrator._boot_id() == "5f0c-boot"
    monkeypatch.setattr(orchestrator, "_BOOT_ID_FILE", tmp_path / "missing")
    assert orchestrator._boot_id() == ""


def test_process_liveness_is_only_judged_on_posix(monkeypatch):
    def windows_kill(*args):
        pytest.fail("os.kill on Windows ends the process")

    monkeypatch.setattr(orchestrator, "os", types.SimpleNamespace(name="nt", kill=windows_kill))
    assert orchestrator._pid_alive(99999) is True

    def gone(pid, sig):
        assert sig == 0
        raise ProcessLookupError

    def other_user(pid, sig):
        raise PermissionError

    for kill, alive in ((gone, False), (other_user, True), (lambda pid, sig: None, True)):
        monkeypatch.setattr(orchestrator, "os", types.SimpleNamespace(name="posix", kill=kill))
        assert orchestrator._pid_alive(99999) is alive


# The lease inside the orchestrator: connections, the loop, and the scheduler rounds.


@pytest.fixture
def lease_orch(monkeypatch):
    """A real CrawlerOrchestrator whose database is the fake lease table; the round's steps
    are recorded instead of run, and every interval is a few milliseconds."""
    for name in ("SimpleCrawler", "SimpleRSSCrawler", "SimpleAPICrawler"):
        monkeypatch.setattr(orchestrator, name, lambda db_url: None)
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    monkeypatch.setattr(orchestrator, "SCHEDULER_INTERVAL_SECONDS", 0.005)
    monkeypatch.setattr(orchestrator, "LEASE_RENEW_SECONDS", 0.01)
    monkeypatch.setattr(orchestrator, "LEASE_RETRY_MAX_SECONDS", 0.04)
    # Half a renewal would be 5 ms here: too tight for a thread on a busy test machine.
    monkeypatch.setattr(orchestrator, "LEASE_CLAIM_TIMEOUT_SECONDS", 2.0, raising=False)
    table = _LeaseTable()
    instance = CrawlerOrchestrator("postgresql://unused@127.0.0.1:5432/unused_test")
    instance._lease_holder = ME
    instance.rounds = 0

    def connect(retries=3, timeout=10):
        table.connects.append((retries, timeout))
        if table.connect_error is not None:
            raise table.connect_error
        return _LeaseConn(table)

    async def step():
        return None

    async def due(wait=True):
        instance.rounds += 1
        return {"queued": 0}

    async def recovery():
        return None

    instance._get_db_conn = connect
    instance.daily_pass_once = step
    instance.paused_retry_once = step
    instance.crawl_health_once = step
    instance.enrich_blank_due_once = step
    instance.run_due_sources_once = due
    instance.recovery_loop = recovery
    instance.table = table
    return instance


async def _until(predicate, seconds=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while not predicate():
        if loop.time() > end:
            raise AssertionError("condition not reached")
        await asyncio.sleep(0.002)


def _lease_logs(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records
            if r.name == "orchestrator" and "lease" in r.getMessage().lower()]


def test_without_the_table_the_scheduler_starts_as_before_with_one_info_line(
    lease_orch, caplog
):
    """The migration is held: production has no scheduler_lease table after this merge."""
    table = lease_orch.table
    table.exists = False
    caplog.set_level(logging.DEBUG, logger="orchestrator")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: lease_orch.rounds >= 3)
        await lease_orch._lease_task  # it ends after the one check
        await asyncio.sleep(0.05)
        await lease_orch.stop()

    asyncio.run(scenario())
    assert table.lease_sql() == [orchestrator._LEASE_TABLE_SQL]  # one read, then never again
    assert table.connects == [(1, orchestrator.LEASE_CONNECT_TIMEOUT)]
    assert table.closes == 1 and table.commits == 1
    logs = _lease_logs(caplog)
    assert logs == [(logging.INFO, logs[0][1])]
    assert "no scheduler_lease table" in logs[0][1]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert not [r for r in caplog.records if r.exc_info]
    assert lease_orch._lease_state == orchestrator.LEASE_NO_TABLE


def test_a_table_dropped_while_running_falls_back_without_errors(lease_orch, caplog):
    """The rollback file drops the table under a running process: the next renewal hits
    UndefinedTable, rolls back, closes its connection, and the scheduler carries on."""
    table = lease_orch.table
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: lease_orch._lease_state == orchestrator.LEASE_HELD)
        table.exists = False
        table.row = None
        await lease_orch._lease_task
        rounds = lease_orch.rounds
        await _until(lambda: lease_orch.rounds >= rounds + 2)
        await lease_orch.stop()

    asyncio.run(scenario())
    assert lease_orch._lease_state == orchestrator.LEASE_NO_TABLE
    assert table.rollbacks >= 1
    assert table.closes == len(table.connects)
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR or r.exc_info]


def test_with_one_process_the_lease_is_always_won_and_renewed_cheaply(lease_orch, caplog):
    table = lease_orch.table
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: table.statements.count(orchestrator._LEASE_CLAIM_SQL) >= 4)
        assert lease_orch.rounds >= 1
        await lease_orch.stop()

    asyncio.run(scenario())
    sql = table.lease_sql()
    # First claim: the table check, a read for the log line, the claim. Then one statement each.
    assert sql[:3] == [orchestrator._LEASE_TABLE_SQL, orchestrator._LEASE_READ_SQL,
                       orchestrator._LEASE_CLAIM_SQL]
    renewals = sql[3:sql.index(orchestrator._LEASE_RELEASE_SQL)]
    assert renewals and set(renewals) == {orchestrator._LEASE_CLAIM_SQL}
    # Every connection is closed again; none is held between renewals.
    assert table.closes == len(table.connects)
    assert table.row is None  # released on stop
    infos = [m for level, m in _lease_logs(caplog) if level == logging.INFO]
    assert any("acquired" in m for m in infos) and any("released" in m for m in infos)
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_live_holder_elsewhere_keeps_the_scheduler_from_running_until_it_lapses(
    lease_orch, caplog
):
    table = lease_orch.table
    table.put(OTHER)
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: table.statements.count(orchestrator._LEASE_CLAIM_SQL) >= 3)
        assert lease_orch.rounds == 0
        assert lease_orch._lease_state == orchestrator.LEASE_OTHER
        assert table.row["holder_id"] == OTHER.holder_id
        table.now = table.row["expires_at"]  # the other process stopped renewing
        await _until(lambda: lease_orch.rounds >= 1)
        assert table.row["holder_id"] == ME.holder_id
        await lease_orch.stop()

    asyncio.run(scenario())
    infos = [m for level, m in _lease_logs(caplog) if level == logging.INFO]
    held_by = [m for m in infos if OTHER.holder_id in m and "held by" in m]
    assert len(held_by) == 1  # said once, not at every check
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_lost_lease_stops_new_rounds_and_says_so_once(lease_orch, caplog):
    table = lease_orch.table
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: lease_orch.rounds >= 1)
        table.put(OTHER)  # taken over, for example after this process stalled past expiry
        await _until(lambda: lease_orch._lease_state == orchestrator.LEASE_OTHER)
        await asyncio.sleep(0.03)
        rounds = lease_orch.rounds
        await asyncio.sleep(0.08)
        assert lease_orch.rounds == rounds
        await lease_orch.stop()

    asyncio.run(scenario())
    warnings = [m for level, m in _lease_logs(caplog) if level == logging.WARNING]
    assert len(warnings) == 1 and "lost" in warnings[0] and OTHER.holder_id in warnings[0]
    assert table.row["holder_id"] == OTHER.holder_id  # stop() never deletes another's lease


def test_a_database_outage_at_startup_waits_warns_once_and_backs_off(lease_orch, caplog):
    table = lease_orch.table
    table.exists = False
    table.connect_error = psycopg2.OperationalError("could not connect")
    caplog.set_level(logging.INFO, logger="orchestrator")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: len(table.connects) >= 4)
        assert lease_orch.rounds == 0
        table.connect_error = None
        await _until(lambda: lease_orch.rounds >= 1)
        await lease_orch.stop()

    asyncio.run(scenario())
    warnings = [m for level, m in _lease_logs(caplog) if level == logging.WARNING]
    assert len(warnings) == 1
    assert "could not connect" in warnings[0]
    assert lease_orch._lease_state == orchestrator.LEASE_NO_TABLE
    assert not [r for r in caplog.records if r.exc_info]


def _record_lease_waits(lease_orch, monkeypatch, count, on_wait=None):
    """Run lease_loop alone with instant sleeps; return the `count` waits it asked for.

    The loop is stopped from inside the sleep, when no claim is in flight, and awaited, so no
    failed claim is left behind to log "Task exception was never retrieved" in a later test.
    """
    waits = []
    real_sleep = asyncio.sleep

    async def sleep(seconds):
        waits.append(seconds)
        if on_wait is not None:
            on_wait(len(waits))
        if len(waits) >= count:
            lease_orch.running = False
        await real_sleep(0)

    monkeypatch.setattr(orchestrator.asyncio, "sleep", sleep)
    lease_orch.running = True
    lease_orch._lease_ok = asyncio.Event()

    asyncio.run(asyncio.wait_for(lease_orch.lease_loop(), 10))
    assert lease_orch._lease_inflight is None
    return waits


def test_the_retry_wait_doubles_up_to_the_cap_once_the_table_has_been_found(
    lease_orch, monkeypatch, caplog
):
    """A failure that is not about connecting (here: the grants were re-run and the table lost
    them) backs off to the cap, and says at ERROR each time it waits the cap."""
    table = lease_orch.table
    table.put(OTHER)
    caplog.set_level(logging.INFO, logger="orchestrator")

    def lose_grants(n):
        if n == 1:
            table.execute_error = psycopg2.errors.InsufficientPrivilege(
                "permission denied for table scheduler_lease")

    waits = _record_lease_waits(lease_orch, monkeypatch, 7, lose_grants)
    renew, cap = orchestrator.LEASE_RENEW_SECONDS, orchestrator.LEASE_RETRY_MAX_SECONDS
    assert renew * 2 < cap < renew * 8
    assert waits[0] == renew  # held elsewhere: checked again after one renewal
    assert waits[1:6] == [min(renew * 2 ** n, cap) for n in range(5)]
    errors = [m for level, m in _lease_logs(caplog) if level == logging.ERROR]
    assert len(errors) == waits[1:].count(cap) >= 3
    assert all("scheduler paused for" in m and "permission denied" in m for m in errors)


def test_until_the_table_is_first_found_retries_stay_one_renewal_apart(
    lease_orch, monkeypatch, caplog
):
    """A database outage at startup: the scheduler waits for the first check, so it is retried
    every renewal, not backed off to the cap; from the second failure on, each says ERROR."""
    lease_orch.table.connect_error = psycopg2.OperationalError("down")
    caplog.set_level(logging.INFO, logger="orchestrator")
    waits = _record_lease_waits(lease_orch, monkeypatch, 5)
    assert waits[:5] == [orchestrator.LEASE_RENEW_SECONDS] * 5
    warnings = [m for level, m in _lease_logs(caplog) if level == logging.WARNING]
    errors = [m for level, m in _lease_logs(caplog) if level == logging.ERROR]
    assert len(warnings) == 1 and "down" in warnings[0]
    assert len(errors) == len(waits) - 1
    assert all("scheduler paused for 0 min" in m for m in errors)


def test_a_slow_renewal_closes_the_gate_before_the_database_lease_can_lapse(
    lease_orch, monkeypatch
):
    """Rounds start only while the last successful claim leaves more than one renewal of the
    lease's lifetime, even when no claim has answered since (a hung connection)."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(orchestrator, "time",
                        types.SimpleNamespace(monotonic=lambda: clock["now"]))
    monkeypatch.setattr(orchestrator, "LEASE_RENEW_SECONDS", 60)
    held = {"state": orchestrator.LEASE_HELD, "expires_at": DB_NOW + TTL, "prior": None}

    async def scenario():
        lease_orch.running = True
        lease_orch._lease_ok = asyncio.Event()
        lease_orch._lease_task = asyncio.get_running_loop().create_future()  # never answers
        lease_orch._note_lease(held, clock["now"])
        await asyncio.wait_for(lease_orch._wait_for_lease(), 1)
        clock["now"] += orchestrator.LEASE_TTL_SECONDS - 60 - 1
        await asyncio.wait_for(lease_orch._wait_for_lease(), 1)
        clock["now"] += 1  # one renewal before the database lease could lapse
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(lease_orch._wait_for_lease(), 0.05)
        assert not lease_orch._lease_ok.is_set()
        lease_orch._note_lease(held, clock["now"])  # the claim answers at last
        await asyncio.wait_for(lease_orch._wait_for_lease(), 1)
        lease_orch._lease_task.cancel()

    asyncio.run(scenario())


def test_a_claim_that_does_not_answer_in_time_counts_as_a_failure(
    lease_orch, monkeypatch, caplog
):
    table = lease_orch.table
    monkeypatch.setattr(orchestrator, "LEASE_CLAIM_TIMEOUT_SECONDS", 0.05)
    caplog.set_level(logging.INFO, logger="orchestrator")
    connect = lease_orch._get_db_conn
    hung = []

    def slow_connect(retries=3, timeout=10):
        if not hung:
            hung.append(True)
            time.sleep(0.4)  # the first connection hangs, inside the claim
        return connect(retries=retries, timeout=timeout)

    lease_orch._get_db_conn = slow_connect

    async def scenario():
        await lease_orch.start()
        await _until(lambda: lease_orch._lease_failures >= 1)
        assert lease_orch._lease_state == orchestrator.LEASE_ERROR
        assert lease_orch.rounds == 0
        await _until(lambda: lease_orch.rounds >= 1)  # the next claim answers
        await lease_orch.stop()

    asyncio.run(scenario())
    warnings = [m for level, m in _lease_logs(caplog) if level == logging.WARNING]
    assert "no answer within 0.05 s" in warnings[0]
    assert table.row is None  # released after the hung claim finished
    assert table.closes == len(table.connects)


def test_a_lease_task_that_dies_says_so(lease_orch, caplog):
    caplog.set_level(logging.INFO, logger="orchestrator")

    def broken(outcome, started, failure=None):
        raise RuntimeError("bookkeeping bug")

    lease_orch._note_lease = broken

    async def scenario():
        await lease_orch.start()
        await _until(lambda: lease_orch._lease_task.done())
        await asyncio.sleep(0.01)
        await lease_orch.stop()

    asyncio.run(scenario())
    errors = [m for level, m in _lease_logs(caplog) if level == logging.ERROR]
    assert len(errors) == 1
    assert "stopped unexpectedly" in errors[0] and "bookkeeping bug" in errors[0]


def test_renewal_failures_keep_rounds_running_only_while_the_lease_is_still_valid(
    lease_orch, monkeypatch, caplog
):
    clock = {"now": 1000.0}
    monkeypatch.setattr(orchestrator, "time",
                        types.SimpleNamespace(monotonic=lambda: clock["now"]))
    caplog.set_level(logging.INFO, logger="orchestrator")
    lease_orch.running = True
    lease_orch._lease_ok = asyncio.Event()

    def note(outcome, failure=None):
        lease_orch._note_lease(outcome, clock["now"], failure)

    note({"state": orchestrator.LEASE_HELD, "expires_at": DB_NOW + TTL, "prior": None})
    assert lease_orch._lease_ok.is_set()
    error, down = {"state": orchestrator.LEASE_ERROR}, psycopg2.OperationalError("down")
    clock["now"] += orchestrator.LEASE_TTL_SECONDS - orchestrator.LEASE_RENEW_SECONDS - 1
    note(error, down)
    assert lease_orch._lease_state == orchestrator.LEASE_HELD and lease_orch._lease_ok.is_set()
    clock["now"] += 1
    note(error, down)  # within one renewal of lapsing: no new round may start
    assert lease_orch._lease_state == orchestrator.LEASE_ERROR
    assert not lease_orch._lease_ok.is_set()
    warnings = [m for level, m in _lease_logs(caplog) if level == logging.WARNING]
    assert len(warnings) == 2 and "paused" in warnings[1]


def test_stop_releases_the_lease_only_when_this_process_holds_it(lease_orch):
    table = lease_orch.table
    table.exists = False

    async def scenario():
        await lease_orch.start()
        await lease_orch._lease_task
        await lease_orch.stop()

    asyncio.run(scenario())
    assert orchestrator._LEASE_RELEASE_SQL not in table.statements


def test_a_release_that_cannot_reach_the_database_does_not_hold_up_shutdown(
    lease_orch, caplog
):
    table = lease_orch.table
    caplog.set_level(logging.INFO, logger="orchestrator")

    def unreachable():
        raise psycopg2.OperationalError("gone")

    async def scenario():
        await lease_orch.start()
        await _until(lambda: lease_orch._lease_state == orchestrator.LEASE_HELD)
        lease_orch._lease_release_once = unreachable
        await lease_orch.stop()

    asyncio.run(scenario())
    warnings = [m for level, m in _lease_logs(caplog) if level == logging.WARNING]
    assert len(warnings) == 1 and "not released" in warnings[0]
    assert table.row["holder_id"] == ME.holder_id  # it lapses by itself
    assert not [r for r in caplog.records if r.exc_info]


def test_the_lease_connection_is_closed_on_every_path(lease_orch):
    table = lease_orch.table
    assert lease_orch._lease_claim_once(True, False)["state"] == orchestrator.LEASE_HELD
    assert (table.commits, table.rollbacks, table.closes) == (1, 0, 1)
    table.execute_error = psycopg2.OperationalError("server closed the connection")
    with pytest.raises(psycopg2.OperationalError):
        lease_orch._lease_claim_once(False, True)
    assert (table.commits, table.rollbacks, table.closes) == (1, 1, 2)
    table.execute_error = None
    table.exists = False
    assert lease_orch._lease_claim_once(False, True) == {"state": orchestrator.LEASE_NO_TABLE}
    assert (table.commits, table.rollbacks, table.closes) == (1, 2, 3)
    assert lease_orch._lease_release_once() is False
    assert table.closes == 4
    assert all(c == (1, orchestrator.LEASE_CONNECT_TIMEOUT) for c in table.connects)


def test_a_disabled_scheduler_starts_no_lease_check(lease_orch, monkeypatch):
    monkeypatch.setenv("AIDJOBS_DISABLE_SCHEDULER", "true")
    asyncio.run(lease_orch.start())
    assert lease_orch._lease_task is None and lease_orch._scheduler_task is None
    assert lease_orch.table.statements == []


def test_the_scheduler_loop_alone_runs_without_a_lease_task(lease_orch):
    """Called directly (as older tests and scripts do), the loop does not wait for a lease."""

    async def scenario():
        lease_orch.running = True
        task = asyncio.ensure_future(lease_orch.scheduler_loop())
        await _until(lambda: lease_orch.rounds >= 2)
        lease_orch.running = False
        task.cancel()

    asyncio.run(scenario())
    assert lease_orch.table.statements == []


def test_the_lease_tasks_use_the_crawler_connection_budget(lease_orch):
    from app import db_connect

    seen = []
    claim = lease_orch._lease_claim_once

    def recording(check_table, held):
        seen.append(db_connect.current_budget())
        return claim(check_table, held)

    lease_orch._lease_claim_once = recording

    async def scenario():
        await lease_orch.start()
        await _until(lambda: len(seen) >= 2)
        await lease_orch.stop()

    asyncio.run(scenario())
    assert set(seen) == {"crawler"}


# --- C-6: the wait between scheduler rounds --------------------------------------------------


class _Schedule:
    """public.sources and the database's clock, answering the due query and the query that
    finds the next due time. Times are seconds on the database's clock."""

    def __init__(self):
        self.now = 0.0
        self.rows = {}
        self.rounds = []
        self.fail_due = None
        self.fail_next = None
        self.connects = 0
        self.closes = 0

    def add(self, source_id, at=None, status="active"):
        self.rows[source_id] = {"id": source_id, "at": at, "status": status}

    def due(self):
        rows = [r for r in self.rows.values() if r["status"] == "active"
                and (r["at"] is None or r["at"] <= self.now)]
        return sorted(rows, key=lambda r: (r["at"] is not None, r["at"] or 0, r["id"]))

    def answer(self, sql, params):
        if sql.startswith("SET LOCAL"):
            return []
        if "org_name" in sql:
            if self.fail_due is not None:
                raise self.fail_due
            rows = self.due()
            if "LIMIT" in sql:
                rows = rows[:params[0]]
            self.rounds.append([r["id"] for r in rows])
            return [{"id": r["id"], "org_name": r["id"], "next_run_at": None} for r in rows]
        if self.fail_next is not None:
            raise self.fail_next
        attempted = set(params["attempted"])
        backlog = any(r["id"] not in attempted for r in self.due()[:params["limit"]])
        later = [r["at"] for r in self.rows.values() if r["status"] == "active"
                 and r["at"] is not None and r["at"] > self.now and r["id"] not in attempted]
        return [(backlog, (min(later) - self.now) if later else None)]


class _ScheduleCursor:
    def __init__(self, table):
        self.table = table
        self.result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.result = self.table.answer(" ".join(sql.split()), params)

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0] if self.result else None


class _ScheduleConn:
    def __init__(self, table):
        self.table = table
        table.connects += 1

    def cursor(self, cursor_factory=None):
        return _ScheduleCursor(self.table)

    def rollback(self):
        pass

    def close(self):
        self.table.closes += 1


@pytest.fixture
def loop_orch(monkeypatch):
    """A real CrawlerOrchestrator on a fake sources table. Each source's crawl follows
    `outcomes[id]` (default "ok"); the periodic tasks are counted; sleeps advance the clock."""
    import app.source_health as source_health

    class _Scorer:
        def __init__(self, db_url):
            pass

        def calculate_health_score(self, source_id, source_data=None):
            return {"score": 80.0, "priority": 5, "components": {"activity": 0.0}}

    monkeypatch.setattr(source_health, "SourceHealthScorer", _Scorer)
    for name in ("SimpleCrawler", "SimpleRSSCrawler", "SimpleAPICrawler"):
        monkeypatch.setattr(orchestrator, name, lambda db_url: None)
    table = _Schedule()
    monkeypatch.setattr(orchestrator, "time", types.SimpleNamespace(
        monotonic=lambda: table.now, time=lambda: 1_800_000_000 + table.now,
        sleep=time.sleep, perf_counter=time.perf_counter))
    instance = CrawlerOrchestrator("postgresql://unused@127.0.0.1:5432/unused_test")
    instance._get_db_conn = lambda retries=3, timeout=10: _ScheduleConn(table)
    instance.schedule = table
    instance.outcomes = {}
    instance.crawl_seconds = 0.0
    instance.crawled = []
    instance.periodic = []
    instance.waits = []

    async def run(source):
        sid = source["id"]
        outcome = instance.outcomes.get(sid, "ok")
        table.now += instance.crawl_seconds
        if outcome == "error":
            raise psycopg2.OperationalError("could not begin")
        if outcome == "locked":
            return {"status": "ok", "crawl_run_id": "other", "started": False}
        if outcome == "refused":
            return {"status": "warn", "crawl_run_id": None, "started": False}
        instance.crawled.append(sid)
        if outcome == "ok":
            table.rows[sid]["at"] = table.now + 86400
        elif outcome == "soon":
            table.rows[sid]["at"] = table.now + 0.01
        return {"status": "ok", "crawl_run_id": f"run-{sid}", "started": True}

    def task(name):
        async def once():
            instance.periodic.append((name, table.now))
            return None
        return once

    instance.run_source_with_lock = run
    instance.daily_pass_once = task("daily_pass")
    instance.paused_retry_once = task("paused_retry")
    instance.crawl_health_once = task("crawl_health")
    instance.enrich_blank_due_once = task("enrich")
    return instance


def _rounds(orch, monkeypatch, count, on_wait=None):
    """Run scheduler_loop until it has waited `count` times; return the waits."""
    real_sleep = asyncio.sleep

    async def sleep(seconds):
        orch.waits.append(seconds)
        orch.schedule.now += seconds
        if on_wait is not None:
            on_wait(len(orch.waits))
        if len(orch.waits) >= count:
            orch.running = False
        await real_sleep(0)

    monkeypatch.setattr(orchestrator.asyncio, "sleep", sleep)
    orch.running = True
    asyncio.run(asyncio.wait_for(orch.scheduler_loop(), 10))
    assert orch.schedule.closes == orch.schedule.connects
    return orch.waits


def _about(wait, seconds):
    return seconds <= wait <= seconds + 2


def test_c6_the_scheduler_sleeps_until_the_next_due_time(loop_orch, monkeypatch):
    loop_orch.schedule.add("a", 45)
    loop_orch.schedule.add("b", 200)
    waits = _rounds(loop_orch, monkeypatch, 2)
    assert _about(waits[0], 45)
    assert loop_orch.crawled == ["a"]
    assert _about(waits[1], 200 - waits[0])


@pytest.mark.parametrize("at", [None, 300, 3600])
def test_c6_the_wait_is_at_most_five_minutes(loop_orch, monkeypatch, at):
    if at is not None:
        loop_orch.schedule.add("a", at)
    loop_orch.schedule.add("paused", 10, status="paused")
    assert _rounds(loop_orch, monkeypatch, 1) == [300]


def test_c6_the_wait_is_measured_on_the_database_clock(loop_orch, monkeypatch, clock):
    # Python's clock is pinned to another day; only the database's interval counts.
    loop_orch.schedule.add("a", 90)
    assert _about(_rounds(loop_orch, monkeypatch, 1)[0], 90)


def test_c6_a_source_due_in_a_moment_still_gets_a_short_real_wait(loop_orch, monkeypatch):
    loop_orch.schedule.add("a", 0.001)
    [wait] = _rounds(loop_orch, monkeypatch, 1)
    assert 1 <= wait <= 3


def test_c6_a_backlog_is_taken_without_sleeping(loop_orch, monkeypatch):
    for n in range(45):
        loop_orch.schedule.add(f"s{n:02d}", -100 + n)
    waits = _rounds(loop_orch, monkeypatch, 3)
    assert waits == [0, 0, 300]
    assert loop_orch.crawled == [f"s{n:02d}" for n in range(45)]
    assert [len(r) for r in loop_orch.schedule.rounds] == [20, 20, 5]


@pytest.mark.parametrize("outcome", ["stuck", "locked", "refused", "error", "soon"])
def test_c6_an_attempted_source_still_due_waits_the_normal_interval(
    loop_orch, monkeypatch, outcome
):
    loop_orch.schedule.add("a", None)
    loop_orch.outcomes["a"] = outcome
    assert _rounds(loop_orch, monkeypatch, 3) == [300, 300, 300]
    assert loop_orch.schedule.rounds == [["a"]] * 3


def test_c6_an_attempted_source_waits_for_the_next_other_due_source(loop_orch, monkeypatch):
    loop_orch.schedule.add("stuck", None)
    loop_orch.schedule.add("later", 120)
    loop_orch.outcomes["stuck"] = "stuck"
    [wait] = _rounds(loop_orch, monkeypatch, 1)
    assert _about(wait, 120)


def test_c6_a_source_already_queued_in_this_process_counts_as_attempted(
    loop_orch, monkeypatch
):
    loop_orch.schedule.add("busy", -10)
    loop_orch.schedule.add("a", -5)
    loop_orch._queued.add("busy")
    assert _rounds(loop_orch, monkeypatch, 1) == [300]
    assert loop_orch.crawled == ["a"]


def test_c6_a_backlog_without_a_started_crawl_waits(loop_orch, monkeypatch):
    for n in range(25):
        loop_orch.schedule.add(f"s{n:02d}", -100 + n)
        loop_orch.outcomes[f"s{n:02d}"] = "locked"
    assert _rounds(loop_orch, monkeypatch, 2) == [300, 300]


@pytest.mark.parametrize("outcome", ["locked", "refused", "error"])
def test_c6_a_source_falling_due_during_a_round_that_started_nothing_waits(
    loop_orch, monkeypatch, outcome
):
    table = loop_orch.schedule
    table.add("a", -10)
    table.add("new", 5)
    loop_orch.outcomes["a"] = outcome
    loop_orch.crawl_seconds = 10
    assert _rounds(loop_orch, monkeypatch, 1) == [300]
    assert table.rounds == [["a"]]
    assert [r["id"] for r in table.due()] == ["a", "new"]


def test_c6_a_source_falling_due_just_after_an_empty_round_waits(loop_orch, monkeypatch):
    table = loop_orch.schedule
    table.add("new", 5)
    select = loop_orch.get_due_sources

    async def then_time_passes(limit=MAX_SOURCES_PER_RUN):
        sources = await select(limit)
        table.now += 10
        return sources

    loop_orch.get_due_sources = then_time_passes
    assert _rounds(loop_orch, monkeypatch, 1) == [300]
    assert table.rounds == [[]]


def test_c6_twenty_stuck_sources_ahead_of_a_backlog_do_not_spin(loop_orch, monkeypatch):
    for n in range(25):
        loop_orch.schedule.add(f"s{n:02d}", -100 + n)
        loop_orch.outcomes[f"s{n:02d}"] = "stuck"
    assert _rounds(loop_orch, monkeypatch, 2) == [300, 300]


def test_c6_a_stuck_source_beside_progress_does_not_stop_the_backlog(loop_orch, monkeypatch):
    loop_orch.schedule.add("stuck", None)
    loop_orch.outcomes["stuck"] = "locked"
    for n in range(30):
        loop_orch.schedule.add(f"s{n:02d}", -100 + n)
    assert _rounds(loop_orch, monkeypatch, 2) == [0, 300]
    assert len(loop_orch.crawled) == 30


def test_c6_a_failed_next_due_read_falls_back_to_five_minutes(loop_orch, monkeypatch, caplog):
    loop_orch.schedule.add("a", 30)
    loop_orch.schedule.fail_next = psycopg2.OperationalError("gone")
    caplog.set_level(logging.WARNING, logger="orchestrator")
    assert _rounds(loop_orch, monkeypatch, 2) == [300, 300]
    assert "next due" in caplog.text


@pytest.mark.parametrize("error", [psycopg2.OperationalError("down"), ValueError("bad")])
def test_c6_scheduler_errors_keep_their_backoff(loop_orch, monkeypatch, error):
    loop_orch.schedule.add("a", 10)
    loop_orch.schedule.fail_due = error
    assert _rounds(loop_orch, monkeypatch, 6) == [300, 300, 300, 300, 600, 300]


def test_c6_an_error_after_a_backlog_round_still_waits(loop_orch, monkeypatch):
    for n in range(25):
        loop_orch.schedule.add(f"s{n:02d}", -100 + n)

    def fail_after_first(n):
        loop_orch.schedule.fail_due = psycopg2.OperationalError("down")

    assert _rounds(loop_orch, monkeypatch, 2, on_wait=fail_after_first) == [0, 300]


def test_c6_periodic_tasks_run_at_start_then_at_most_every_five_minutes(loop_orch, monkeypatch):
    for n in range(1, 15):
        loop_orch.schedule.add(f"s{n:02d}", n * 60)
    _rounds(loop_orch, monkeypatch, 14)
    names = ["daily_pass", "paused_retry", "crawl_health", "enrich"]
    assert [name for name, _at in loop_orch.periodic[:4]] == names
    for name in names:
        times = [at for task, at in loop_orch.periodic if task == name]
        assert times[0] == 0
        assert 3 <= len(times) < len(loop_orch.schedule.rounds) / 3
        assert all(300 <= b - a <= 302 for a, b in zip(times, times[1:]))


def test_c6_a_round_without_periodic_tasks_wakes_when_they_are_due(loop_orch, monkeypatch):
    loop_orch.schedule.add("a", 100)
    first, second, _third = _rounds(loop_orch, monkeypatch, 3)
    assert _about(first, 100)
    assert second == pytest.approx(300 - first)
    assert [at for name, at in loop_orch.periodic if name == "daily_pass"] == [0, 300]


def test_c6_overdue_periodic_tasks_still_leave_a_one_second_wait(loop_orch, monkeypatch):
    loop_orch.schedule.add("a", 100)
    loop_orch.crawl_seconds = 250  # the second round outlasts the periodic interval
    first, second = _rounds(loop_orch, monkeypatch, 2)
    assert _about(first, 100)
    assert second == 1


def test_c6_periodic_tasks_are_not_repeated_during_a_backlog(loop_orch, monkeypatch):
    for n in range(60):
        loop_orch.schedule.add(f"s{n:02d}", -100 + n)
    _rounds(loop_orch, monkeypatch, 3)
    assert len(loop_orch.periodic) == 4


def test_c6_a_long_crawl_round_does_not_bring_enrich_round_sooner(loop_orch, monkeypatch):
    loop_orch.schedule.add("a", -1)
    loop_orch.schedule.add("b", 400)
    loop_orch.crawl_seconds = 250

    def quick_from_now(n):
        loop_orch.crawl_seconds = 0

    _rounds(loop_orch, monkeypatch, 4, on_wait=quick_from_now)
    for name in ("daily_pass", "paused_retry", "crawl_health", "enrich"):
        times = [at for task, at in loop_orch.periodic if task == name]
        assert len(times) >= 2
        assert all(b - a >= 300 for a, b in zip(times, times[1:]))


def test_c6_the_round_keeps_its_return_shape(loop_orch):
    loop_orch.schedule.add("a")
    loop_orch.schedule.add("b")
    assert asyncio.run(loop_orch.run_due_sources_once()) == {"queued": 2}
    assert asyncio.run(loop_orch.run_due_sources_once()) == {"queued": 0}


def test_c6_a_stop_ends_the_wait_at_once(loop_orch):
    loop_orch.schedule.add("a", 200)

    async def scenario():
        loop_orch.running = True
        task = loop_orch._scheduler_task = asyncio.ensure_future(loop_orch.scheduler_loop())
        await _until(lambda: loop_orch.schedule.connects >= 2
                     and loop_orch.schedule.closes == loop_orch.schedule.connects)
        await asyncio.sleep(0.05)
        await asyncio.wait_for(loop_orch.stop(), 2)
        await asyncio.wait({task}, timeout=2)
        return task

    task = asyncio.run(scenario())
    assert task.cancelled()
