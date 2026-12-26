"""Connections end their open transaction before they are closed (PgBouncer can then reuse them),
and are reused inside the process (S-1, T6-15).

The pool tests use fake connections (no database); the same reuse, rollback and reset against a
real PostgreSQL server are in tests/test_source_lifecycle_db.py.
"""

import asyncio
import gc
import logging
import threading
import time
from pathlib import Path

import psycopg2
import psycopg2.extensions as ext
import pytest

from app import db_connect


class FakeConnection:
    def __init__(self, status, closed=0, fail=False):
        self.status, self.closed, self.fail, self.rolled_back = status, closed, fail, False

    def get_transaction_status(self):
        return self.status

    def rollback(self):
        if self.fail:
            raise psycopg2.OperationalError("connection lost")
        self.rolled_back = True


@pytest.mark.parametrize("status,expected", [
    (ext.TRANSACTION_STATUS_INTRANS, True),
    (ext.TRANSACTION_STATUS_INERROR, True),
    (ext.TRANSACTION_STATUS_IDLE, False),
    (ext.TRANSACTION_STATUS_ACTIVE, False),
    (ext.TRANSACTION_STATUS_UNKNOWN, False),
])
def test_only_an_open_transaction_is_rolled_back(status, expected):
    conn = FakeConnection(status)
    db_connect.end_open_transaction(conn)
    assert conn.rolled_back is expected


def test_a_closed_connection_is_left_alone():
    conn = FakeConnection(ext.TRANSACTION_STATUS_INTRANS, closed=1)
    db_connect.end_open_transaction(conn)
    assert conn.rolled_back is False


def test_a_failing_rollback_never_raises():
    db_connect.end_open_transaction(FakeConnection(ext.TRANSACTION_STATUS_INTRANS, fail=True))


def _fake_connect(monkeypatch, libpq=140000):
    # These tests pin the wrapper as it was before the pool: the pool's off switch keeps it so.
    monkeypatch.setenv(db_connect.POOL_SWITCH, "0")
    seen = []
    monkeypatch.setattr(psycopg2, "connect", lambda *a, **k: seen.append((a, k)) or "connection")
    monkeypatch.setattr(psycopg2, "__libpq_version__", libpq)
    return seen


def test_install_adds_the_connection_class_once(monkeypatch):
    seen = _fake_connect(monkeypatch)
    assert db_connect.install() is True
    assert db_connect.install() is False  # a second call changes nothing

    assert psycopg2.connect("dsn", connect_timeout=5) == "connection"
    assert seen[-1] == (("dsn",), {
        "connect_timeout": 5,
        "connection_factory": db_connect.RollbackOnCloseConnection,
        "tcp_user_timeout": db_connect.TCP_USER_TIMEOUT_MS,
    })
    psycopg2.connect(host="h", port=5432)
    assert seen[-1][1]["connection_factory"] is db_connect.RollbackOnCloseConnection


def test_install_respects_a_connection_class_chosen_by_the_caller(monkeypatch):
    seen = _fake_connect(monkeypatch)
    db_connect.install()
    other = object()
    psycopg2.connect("dsn", connection_factory=other)
    psycopg2.connect("dsn", other)
    assert seen[0][1]["connection_factory"] is other
    assert seen[1][0] == ("dsn", other)
    assert "connection_factory" not in seen[1][1]


def test_install_keeps_a_timeout_the_caller_gave(monkeypatch):
    seen = _fake_connect(monkeypatch)
    db_connect.install()
    psycopg2.connect("dsn", tcp_user_timeout=1000)
    psycopg2.connect("host=h tcp_user_timeout=2000 dbname=d")
    assert seen[0][1]["tcp_user_timeout"] == 1000
    assert "tcp_user_timeout" not in seen[1][1]


def test_install_adds_no_timeout_for_an_old_libpq(monkeypatch):
    seen = _fake_connect(monkeypatch, libpq=110000)
    db_connect.install()
    psycopg2.connect("dsn")
    assert "tcp_user_timeout" not in seen[0][1]
    assert seen[0][1]["connection_factory"] is db_connect.RollbackOnCloseConnection


# --- the pool (S-1) ----------------------------------------------------------------------------


class _Cursor:
    def __init__(self, conn):
        self.conn, self.closed = conn, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def execute(self, sql, params=None):
        if self.closed:
            raise psycopg2.InterfaceError("cursor already closed")
        self.conn.run(sql)

    def close(self):
        self.closed = True


class PoolConn:
    """A psycopg2 connection as the pool sees it: transaction status, session settings, close."""

    def __init__(self, number):
        self.number = number
        self.closed = 0
        self.status = ext.TRANSACTION_STATUS_IDLE
        self.autocommit = False
        self.isolation_level = self.readonly = self.deferrable = None
        self.cursor_factory = None
        self.encoding = "UTF8"
        self.string_types, self.binary_types = {}, {}
        self.notices, self.notifies = [], []
        self.sql, self.rollbacks, self.real_closes = [], 0, 0
        self.fail_rollback = self.fail_poll = False
        self.lent = False
        # DateStyle as the server reports it; DISCARD ALL puts the server's default back.
        self.datestyle = self.default_datestyle = "ISO, MDY"
        self.datestyle_can_be_set = True
        self.cursor_classes = []

    def run(self, sql):
        self.sql.append(sql)
        if sql == "DISCARD ALL":
            self.datestyle = self.default_datestyle
        elif sql == "SET DATESTYLE TO 'ISO'" and self.datestyle_can_be_set:
            self.datestyle = "ISO, " + self.default_datestyle.split(", ")[1]

    def get_parameter_status(self, name):
        return self.datestyle if name == "DateStyle" else None

    def get_transaction_status(self):
        return self.status

    def rollback(self):
        if self.fail_rollback:
            raise psycopg2.OperationalError("connection lost")
        self.rollbacks += 1
        self.status = ext.TRANSACTION_STATUS_IDLE

    def poll(self):
        if self.fail_poll:
            self.closed = 2
            raise psycopg2.OperationalError("server closed the connection unexpectedly")

    def set_session(self, isolation_level=None, readonly=None, deferrable=None):
        for name, value in (("isolation_level", isolation_level), ("readonly", readonly),
                            ("deferrable", deferrable)):
            if value is not None:
                setattr(self, name, None if value == "DEFAULT" else value)

    def cursor(self, name=None, cursor_factory=None):
        self.cursor_classes.append(cursor_factory)
        return _Cursor(self)

    def close(self):
        self.closed = 1
        self.real_closes += 1


class Opener:
    """Stands in for the real psycopg2.connect: a new PoolConn per call (a login)."""

    def __init__(self):
        self.calls, self.made = [], []
        self.lock = threading.Lock()

    def __call__(self, *args, **kwargs):
        with self.lock:
            self.calls.append((args, kwargs))
            conn = PoolConn(len(self.made) + 1)
            self.made.append(conn)
        return conn


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _raw(conn):
    """The real connection behind a pooled one."""
    return object.__getattribute__(conn, "_conn")


@pytest.fixture
def pooled(monkeypatch):
    monkeypatch.delenv(db_connect.POOL_SWITCH, raising=False)
    monkeypatch.setattr(psycopg2, "__libpq_version__", 140000)
    clock, opener = Clock(), Opener()
    pool = db_connect.ConnectionPool({"public": 2, "crawler": 2, "catalogue": 1},
                                     wait_timeout=0.2, max_age=600, max_idle=120,
                                     summary_every=3600, clock=clock, reaper=False)
    return db_connect.wrap(opener, pool=pool), pool, opener, clock


def test_two_connections_in_a_row_share_one_login(pooled):
    connect, pool, opener, _ = pooled
    first = connect("dsn", connect_timeout=5)
    raw = _raw(first)
    first.close()
    second = connect("dsn", connect_timeout=10)  # how long a login may take is not the session
    assert _raw(second) is raw and raw.real_closes == 0
    assert len(opener.calls) == 1
    assert pool.stats()["logins"] == 1 and pool.stats()["reuses"] == 1
    # The login itself still gets the class and the timeout the wrapper always added.
    assert opener.calls[0] == (("dsn",), {
        "connect_timeout": 5,
        "connection_factory": db_connect.RollbackOnCloseConnection,
        "tcp_user_timeout": db_connect.TCP_USER_TIMEOUT_MS,
    })


def test_different_connect_arguments_never_share_a_connection(pooled):
    connect, _, opener, _ = pooled
    for args, kwargs in ((("dsn",), {}), (("other",), {}), (("dsn",), {"cursor_factory": dict}),
                         ((), {"dsn": "dsn"})):
        connect(*args, **kwargs).close()
    assert len(opener.calls) == 4


def test_close_returns_the_connection_to_the_pool(pooled):
    connect, pool, _, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    assert pool.stats()["in_use"]["public"] == 1
    conn.close()
    assert conn.closed == 1 and raw.closed == 0 and raw.real_closes == 0
    assert pool.stats()["idle"]["public"] == 1 and pool.stats()["in_use"]["public"] == 0
    conn.close()  # a second close changes nothing
    assert pool.stats()["idle"]["public"] == 1
    with pytest.raises(psycopg2.InterfaceError):
        conn.cursor()


def test_a_late_close_cannot_take_the_next_callers_connection(pooled):
    connect, pool, _, _ = pooled
    first = connect("dsn")
    first.close()
    second = connect("dsn")
    first.close()
    assert _raw(second).closed == 0 and second.closed == 0
    assert pool.stats()["in_use"]["public"] == 1 and pool.stats()["idle"]["public"] == 0


@pytest.mark.parametrize("status", [ext.TRANSACTION_STATUS_INTRANS,
                                    ext.TRANSACTION_STATUS_INERROR])
def test_an_open_transaction_is_rolled_back_and_the_session_reset_on_return(pooled, status):
    connect, _, _, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    conn.autocommit = True
    conn.set_session(readonly=True, isolation_level="SERIALIZABLE", deferrable=True)
    conn.cursor_factory = dict
    raw.notices.append("NOTICE: x")
    raw.notifies.append("channel")
    raw.status = status
    conn.close()
    assert raw.rollbacks == 1
    assert raw.sql == ["DISCARD ALL"]
    assert raw.cursor_classes == [ext.cursor]  # a plain cursor, whatever class the caller chose
    assert raw.autocommit is False
    assert (raw.isolation_level, raw.readonly, raw.deferrable) == (None, None, None)
    assert raw.cursor_factory is None and raw.notices == [] and raw.notifies == []
    assert _raw(connect("dsn")) is raw


def test_the_reset_restores_the_cursor_class_the_caller_connected_with(pooled):
    connect, _, opener, _ = pooled

    def opened_with_factory(*args, **kwargs):
        conn = opener(*args, **kwargs)
        conn.cursor_factory = kwargs.get("cursor_factory")
        return conn

    pool = db_connect.ConnectionPool(reaper=False)
    connect = db_connect.wrap(opened_with_factory, pool=pool)
    conn = connect("dsn", cursor_factory=dict)
    conn.cursor_factory = list
    conn.close()
    assert _raw(connect("dsn", cursor_factory=dict)).cursor_factory is dict


def test_a_connection_with_a_running_query_is_closed_not_kept(pooled):
    connect, pool, opener, _ = pooled
    conn = connect("dsn")
    _raw(conn).status = ext.TRANSACTION_STATUS_ACTIVE
    conn.close()
    assert opener.made[0].real_closes == 1 and pool.stats()["idle"]["public"] == 0


@pytest.mark.parametrize("breaks", ["closed", "rollback", "encoding", "type caster"])
def test_a_broken_or_changed_connection_is_closed_not_kept(pooled, breaks):
    connect, pool, opener, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    if breaks == "closed":
        raw.closed = 2
    elif breaks == "rollback":
        raw.status, raw.fail_rollback = ext.TRANSACTION_STATUS_INTRANS, True
    elif breaks == "encoding":
        raw.encoding = "LATIN1"
    else:
        raw.string_types[25] = object()
    conn.close()
    assert pool.stats()["idle"]["public"] == 0 and pool.stats()["discarded"] == 1
    assert _raw(connect("dsn")) is not raw and len(opener.calls) == 2


def test_a_connection_the_server_closed_while_idle_is_replaced(pooled):
    connect, pool, opener, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    conn.close()
    raw.fail_poll = True
    again = connect("dsn")
    assert _raw(again) is not raw and raw.real_closes == 1
    assert len(opener.calls) == 2 and pool.stats()["reuses"] == 0


def test_a_connection_the_server_ended_with_a_message_while_idle_is_replaced(pooled):
    # PostgreSQL's "terminating connection" or PgBouncer's "server conn crashed?": libpq keeps
    # the message as a notice, poll() succeeds and the connection still looks open.
    connect, pool, opener, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    conn.close()
    raw.notices.append("FATAL:  terminating connection due to administrator command\n")
    again = connect("dsn")
    assert _raw(again) is not raw and raw.real_closes == 1
    assert len(opener.calls) == 2 and pool.stats()["reuses"] == 0


def test_an_old_connection_is_closed_instead_of_reused(pooled):
    connect, _, opener, clock = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    clock.now += 500
    conn.close()
    clock.now += 100  # 600 s old, idle for 100 s
    assert _raw(connect("dsn")) is not raw
    assert raw.real_closes == 1 and len(opener.calls) == 2


def test_a_connection_past_its_age_when_returned_is_closed(pooled):
    connect, pool, _, clock = pooled
    conn = connect("dsn")
    clock.now += 601
    conn.close()
    assert pool.stats()["idle"]["public"] == 0
    assert pool.stats()["discarded"] == 1


def test_an_idle_connection_is_closed_after_the_idle_limit(pooled):
    connect, pool, opener, clock = pooled
    connect("dsn").close()
    clock.now += 119
    pool.reap()
    assert pool.stats()["idle"]["public"] == 1
    clock.now += 1
    pool.reap()  # the reaper thread does this every 30 s, with no caller needed
    assert pool.stats()["idle"]["public"] == 0 and opener.made[0].real_closes == 1


def test_an_exhausted_budget_waits_then_gives_an_unpooled_connection(pooled, caplog):
    connect, pool, opener, _ = pooled
    held = [connect("dsn"), connect("dsn")]
    started = time.monotonic()
    with caplog.at_level(logging.WARNING, logger="app.db_connect"):
        extra = connect("dsn")
    assert time.monotonic() - started >= 0.2
    assert isinstance(extra, PoolConn)  # an ordinary connection: its close() is a real close
    assert pool.stats()["wait_timeouts"] == 1 and pool.stats()["unpooled"] == 1
    assert any("[db_pool] wait timeout" in r.getMessage() for r in caplog.records)
    assert len(opener.calls) == 3
    for conn in held:
        conn.close()
    assert pool.stats()["idle"]["public"] == 2


def test_a_full_budget_on_the_event_loop_gives_an_unpooled_connection_at_once(pooled, caplog):
    connect, pool, opener, _ = pooled
    pool.wait_timeout = 5
    held = [connect("dsn"), connect("dsn")]

    async def endpoint():  # an async route calling psycopg2.connect on the loop's own thread
        started = time.monotonic()
        conn = connect("dsn")
        return conn, time.monotonic() - started

    with caplog.at_level(logging.WARNING, logger="app.db_connect"):
        extra, took = asyncio.run(endpoint())
    assert took < 1 and isinstance(extra, PoolConn)
    stats = pool.stats()
    assert (stats["full_in_loop"], stats["unpooled"], stats["wait_timeouts"]) == (1, 1, 0)
    assert any("[db_pool] budget full on the event loop" in r.getMessage()
               for r in caplog.records)
    # A worker thread started from the loop has no running loop of its own: it waits.
    pool.wait_timeout = 0.1

    async def in_a_thread():
        return await asyncio.to_thread(connect, "dsn")

    assert isinstance(asyncio.run(in_a_thread()), PoolConn)
    assert pool.stats()["wait_timeouts"] == 1 and pool.stats()["full_in_loop"] == 1
    for conn in held:
        conn.close()
    assert len(opener.calls) == 4


def test_the_wait_for_a_full_budget_is_short():
    assert db_connect.WAIT_TIMEOUT_S <= 0.05


def test_a_waiting_caller_gets_the_connection_another_returns(pooled):
    connect, pool, opener, _ = pooled
    pool.wait_timeout = 5
    held = [connect("dsn"), connect("dsn")]
    threading.Timer(0.05, held[0].close).start()
    conn = connect("dsn")
    assert _raw(conn) is opener.made[0]
    assert pool.stats()["wait_timeouts"] == 0 and len(opener.calls) == 2


def test_idle_connections_for_other_arguments_make_room(pooled):
    connect, pool, opener, _ = pooled
    connect("a").close()
    connect("b").close()
    assert pool.stats()["idle"]["public"] == 2
    connect("c")
    assert opener.made[0].real_closes == 1  # the least recently used one
    assert pool.stats()["wait_timeouts"] == 0


def test_each_kind_of_work_has_its_own_budget(pooled):
    connect, pool, opener, _ = pooled
    held = [connect("dsn"), connect("dsn")]
    with db_connect.budget("crawler"):
        crawler = [connect("dsn"), connect("dsn")]
    with db_connect.budget("unknown"):  # an unknown name counts as public
        assert isinstance(connect("dsn"), PoolConn)
    assert pool.stats()["in_use"] == {"public": 2, "crawler": 2, "catalogue": 0}
    assert pool.stats()["wait_timeouts"] == 1
    for conn in held + crawler:
        conn.close()
    with db_connect.budget("crawler"):
        assert _raw(connect("dsn")) in opener.made[2:4]


def test_the_budget_follows_tasks_and_threads_started_inside_it():
    async def inside():
        return db_connect.current_budget(), await asyncio.to_thread(db_connect.current_budget)

    async def main():
        with db_connect.budget("crawler"):
            task = asyncio.ensure_future(inside())
        assert db_connect.current_budget() == "public"
        return await task

    assert asyncio.run(main()) == ("crawler", "crawler")

    @db_connect.uses_budget("catalogue")
    def catalogue_pass():
        return db_connect.current_budget()

    assert catalogue_pass() == "catalogue" and db_connect.current_budget() == "public"


def test_orchestrator_tasks_use_the_crawler_budget():
    from orchestrator import CrawlerOrchestrator

    orch = object.__new__(CrawlerOrchestrator)
    orch._tasks = set()

    async def crawl():
        return db_connect.current_budget(), await asyncio.to_thread(db_connect.current_budget)

    async def main():
        return await orch._track(crawl())

    assert asyncio.run(main()) == ("crawler", "crawler")


def test_the_catalogue_pass_uses_the_catalogue_budget(monkeypatch):
    from app import catalogue_rebuild, landings, public_search_index, title_facts_cache

    seen = []

    def refuse():
        seen.append(db_connect.current_budget())
        raise RuntimeError("stop here")

    monkeypatch.setattr(title_facts_cache, "rebuild_sync", refuse)
    monkeypatch.setattr(landings, "load_open_landing_jobs", refuse)
    monkeypatch.setattr(public_search_index, "_last_failed_at", None)
    assert catalogue_rebuild._rebuild_pass_keep_previous_on_error() is False
    assert seen == ["catalogue", "catalogue"]


def test_connections_the_pool_cannot_compare_or_reset_are_not_pooled(pooled):
    connect, pool, opener, _ = pooled
    other = object()
    assert connect("dsn", connection_factory=other) is opener.made[0]
    assert connect("dsn", other) is opener.made[1]
    assert connect("dsn", async_=True) is opener.made[2]
    assert connect("dsn", **{"async": 1}) is opener.made[3]
    assert connect("dsn", options=["unhashable"]) is opener.made[4]
    assert opener.calls[0][1]["connection_factory"] is other
    assert pool.stats()["logins"] == 0 and pool.stats()["in_use"]["public"] == 0


def test_the_off_switch_restores_the_old_behaviour(pooled, monkeypatch):
    connect, pool, opener, _ = pooled
    monkeypatch.setenv(db_connect.POOL_SWITCH, "0")
    conn = connect("dsn", connect_timeout=5)
    assert conn is opener.made[0]
    assert opener.calls[0] == (("dsn",), {
        "connect_timeout": 5,
        "connection_factory": db_connect.RollbackOnCloseConnection,
        "tcp_user_timeout": db_connect.TCP_USER_TIMEOUT_MS,
    })
    connect("dsn").close()
    assert len(opener.calls) == 2 and opener.made[1].real_closes == 1
    assert pool.stats()["logins"] == 0


def test_a_connection_lent_before_the_switch_is_turned_off_is_closed_on_return(pooled,
                                                                             monkeypatch):
    connect, pool, opener, _ = pooled
    conn = connect("dsn")
    monkeypatch.setenv(db_connect.POOL_SWITCH, "0")
    conn.close()
    assert opener.made[0].real_closes == 1 and pool.stats()["idle"]["public"] == 0


def test_after_a_fork_inherited_connections_are_neither_used_nor_closed(pooled, monkeypatch):
    connect, pool, opener, _ = pooled
    parent = db_connect._getpid()
    connect("dsn").close()
    lent = connect("other")
    inherited = opener.made[:2]
    before = [list(c.sql) for c in inherited]
    monkeypatch.setattr(db_connect, "_getpid", lambda: parent + 1)
    fresh = connect("dsn")
    assert _raw(fresh) is opener.made[2]
    lent.close()
    assert [c.real_closes for c in inherited] == [0, 0]
    assert [c.sql for c in inherited] == before and inherited[1].rollbacks == 0
    assert pool.stats()["idle"]["public"] == 0


def test_a_connection_dropped_without_close_frees_its_place(pooled):
    connect, pool, opener, _ = pooled
    connect("dsn")
    connect("dsn")
    gc.collect()
    assert pool.stats()["in_use"]["public"] == 0
    connect("dsn")
    assert pool.stats()["wait_timeouts"] == 0 and len(opener.calls) == 3


def test_with_block_gives_the_pooled_connection(pooled):
    connect, _, _, _ = pooled

    class Raw(PoolConn):
        def __enter__(self):
            self.entered = True
            return self

        def __exit__(self, *exc):
            self.exited = exc
            return False

    pool = db_connect.ConnectionPool(reaper=False)
    connect = db_connect.wrap(lambda *a, **k: Raw(1), pool=pool)
    with connect("dsn") as conn:
        assert isinstance(conn, db_connect.PooledConnection)
    assert _raw(conn).entered and _raw(conn).exited == (None, None, None)


def test_many_threads_never_share_a_connection(pooled):
    connect, pool, opener, _ = pooled
    pool.budgets["public"] = pool.idle_per_budget = 4
    pool.wait_timeout = 5
    shared = []

    def work():
        for _ in range(50):
            conn = connect("dsn")
            raw = _raw(conn) if isinstance(conn, db_connect.PooledConnection) else conn
            if raw.lent:
                shared.append(raw)
            raw.lent = True
            time.sleep(0)
            raw.lent = False
            conn.close()

    threads = [threading.Thread(target=work) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    stats = pool.stats()
    assert shared == []
    assert stats["logins"] <= 4 and stats["wait_timeouts"] == 0
    assert stats["logins"] + stats["reuses"] == 16 * 50
    assert stats["in_use"]["public"] == 0 and stats["idle"]["public"] == stats["logins"]


def test_the_counts_are_logged_once_an_hour(pooled, caplog):
    connect, _, _, clock = pooled
    with caplog.at_level(logging.INFO, logger="app.db_connect"):
        connect("dsn").close()
        connect("dsn").close()
        clock.now += 3600
        connect("dsn").close()
    lines = [r.getMessage() for r in caplog.records if "[db_pool] summary" in r.getMessage()]
    assert len(lines) == 1
    assert "logins=1 reuses=1 wait_timeouts=0" in lines[0]
    assert any("[db_pool] on: budgets public=2, crawler=2, catalogue=1" in r.getMessage()
               for r in caplog.records)


def test_a_failed_login_gives_its_place_back(pooled):
    connect, pool, _, _ = pooled

    def refuse(*args, **kwargs):
        raise psycopg2.OperationalError("refused")

    connect = db_connect.wrap(refuse, pool=pool)
    for _ in range(3):
        with pytest.raises(psycopg2.OperationalError):
            connect("dsn")
    assert pool.stats()["wait_timeouts"] == 0 and pool._opening["public"] == 0


def test_the_default_budgets_fit_under_pgbouncer():
    # infra/pgbouncer/pgbouncer.ini: default_pool_size = 14, session mode; the role allows 15.
    ini = Path(db_connect.__file__).resolve().parents[3] / "infra" / "pgbouncer" / "pgbouncer.ini"
    text = ini.read_text(encoding="utf-8")
    assert "pool_mode = session" in text and "default_pool_size = 14" in text
    assert "reserve_pool_size = 0" in text
    assert sum(db_connect.BUDGETS.values()) <= 11
    assert set(db_connect.BUDGETS) == {"public", "crawler", "catalogue"}
    # Idle pooled connections each hold a server connection: at most 6, leaving 8 when quiet.
    pinned_idle = sum(min(db_connect.IDLE_PER_BUDGET, b) for b in db_connect.BUDGETS.values())
    assert pinned_idle <= 6


def test_at_most_two_connections_per_budget_stay_idle(pooled):
    _, pool, opener, _ = pooled
    pool.budgets["public"] = 4
    connect = db_connect.wrap(opener, pool=pool)
    held = [connect("dsn") for _ in range(4)]
    for conn in held:
        conn.close()
    stats = pool.stats()
    assert stats["idle"]["public"] == 2 and stats["discarded"] == 2
    assert [c.real_closes for c in opener.made] == [1, 1, 0, 0]  # the least recently used go
    assert _raw(connect("dsn")) is opener.made[3]


def test_a_cursor_kept_after_close_cannot_reach_the_next_callers_session(pooled):
    connect, _, _, _ = pooled
    first = connect("dsn")
    raw = _raw(first)
    kept = first.cursor()
    with first.cursor() as done:
        done.execute("SELECT 0")
    first.close()
    assert kept.closed
    second = connect("dsn")
    assert _raw(second) is raw  # the same session, now the next caller's
    before = list(raw.sql)
    with pytest.raises(psycopg2.InterfaceError):
        kept.execute("DELETE FROM jobs")
    assert raw.sql == before
    second.close()


def test_closing_from_many_threads_at_once_gives_the_connection_back_once(pooled):
    connect, pool, _, _ = pooled
    for _ in range(20):
        conn = connect("dsn")
        gate = threading.Barrier(8)

        def close(conn=conn, gate=gate):
            gate.wait()
            conn.close()

        threads = [threading.Thread(target=close) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert pool.stats()["idle"]["public"] == 1
    stats = pool.stats()
    assert stats["discarded"] == 0 and stats["logins"] == 1 and stats["reuses"] == 19


def test_dates_stay_iso_when_the_servers_default_is_not(pooled):
    connect, pool, _, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    raw.default_datestyle = "SQL, DMY"  # psycopg2 set ISO at login; DISCARD ALL undoes it
    conn.close()
    assert raw.sql == ["DISCARD ALL", "SET DATESTYLE TO 'ISO'"]
    assert raw.datestyle == "ISO, DMY" and pool.stats()["idle"]["public"] == 1


def test_a_connection_whose_dates_cannot_be_made_iso_is_closed(pooled):
    connect, pool, _, _ = pooled
    conn = connect("dsn")
    raw = _raw(conn)
    raw.default_datestyle, raw.datestyle_can_be_set = "SQL, DMY", False
    conn.close()
    assert raw.real_closes == 1 and pool.stats()["discarded"] == 1


def test_the_first_use_is_logged_outside_the_pools_lock(pooled):
    connect, pool, _, _ = pooled
    free = []

    class Check(logging.Handler):
        def emit(self, record):
            if "[db_pool] on:" in record.getMessage():
                got = pool._cond.acquire(blocking=False)
                free.append(got)
                if got:
                    pool._cond.release()

    handler = Check()
    logger = logging.getLogger("app.db_connect")
    logger.addHandler(handler)
    old = logger.level
    logger.setLevel(logging.INFO)
    try:
        connect("dsn").close()
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old)
    assert free == [True]