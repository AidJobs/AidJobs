"""T-1 safety net: which sources the scheduler picks, how it connects, and where a crawl goes.

Covers CrawlerOrchestrator._due_sources / get_due_sources (a fake connection records the SQL and
returns rows; a fake health scorer supplies scores), _get_db_conn (psycopg2.connect, the name
lookup and the sleeps are monkeypatched), and crawl_source's dispatch by source type. No real
database, no network. The process split (S-2..S-5) must keep these answers or change these tests
on purpose. S-1 changed _get_db_conn on purpose: the URL is no longer rebuilt around the IPv4
address (which encoded a "%" in the password twice); the address goes to libpq as hostaddr.
"""
from __future__ import annotations

import asyncio
import logging
import socket
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import psycopg2
import pytest
from psycopg2.extensions import make_dsn, parse_dsn
from psycopg2.extras import RealDictCursor

import app.source_health as source_health
import orchestrator
from contracts.outbound import current_budget
from orchestrator import MAX_SOURCES_PER_RUN, CrawlerOrchestrator

NOW = datetime(2026, 12, 26, 3, 0, 0)  # 03:00 UTC: off-peak unless a test says otherwise
NOW_UTC = NOW.replace(tzinfo=timezone.utc)


class _Clock(datetime):
    hour_now = 3

    @classmethod
    def utcnow(cls):
        return NOW.replace(hour=cls.hour_now)

    @classmethod
    def now(cls, tz=None):
        base = cls.utcnow()
        return base.replace(tzinfo=tz) if tz is not None else base


class _Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.statements.append((" ".join(sql.split()), params))
        if self.conn.fail_on_execute:
            raise psycopg2.OperationalError("server closed the connection")

    def fetchall(self):
        return [dict(row) for row in self.conn.rows]


class _Conn:
    def __init__(self, rows=(), fail_on_execute=False):
        self.rows = list(rows)
        self.fail_on_execute = fail_on_execute
        self.statements = []
        self.factories = []
        self.closed = 0

    def cursor(self, cursor_factory=None):
        self.factories.append(cursor_factory)
        return _Cursor(self)

    def close(self):
        self.closed += 1


class _Scorer:
    """Stands in for app.source_health.SourceHealthScorer; scores by source id."""

    scores: dict = {}
    made: list = []
    calls: list = []

    def __init__(self, db_url):
        _Scorer.made.append(db_url)

    def calculate_health_score(self, source_id, source_data=None):
        _Scorer.calls.append((source_id, source_data))
        priority, activity = _Scorer.scores[source_id]
        return {"score": 70.0, "priority": priority, "components": {"activity": activity}}


@pytest.fixture
def scheduler(monkeypatch):
    _Clock.hour_now = 3
    _Scorer.scores, _Scorer.made, _Scorer.calls = {}, [], []
    monkeypatch.setattr(orchestrator, "datetime", _Clock)
    monkeypatch.setattr(source_health, "SourceHealthScorer", _Scorer)
    orch = object.__new__(CrawlerOrchestrator)
    orch.db_url = "postgresql://scheduler@10.255.255.1/db"
    return orch


def _row(source_id, *, next_run_at=None, **extra):
    row = {"id": source_id, "org_name": f"Org {source_id}", "careers_url": "https://x.example/",
           "source_type": "html", "org_type": "ngo", "parser_hint": None,
           "crawl_frequency_days": None, "consecutive_failures": 0, "consecutive_nochange": 0,
           "last_crawled_at": None, "next_run_at": next_run_at, "status": "active",
           "last_crawl_status": None}
    row.update(extra)
    return row


def _due(orch, conn, limit=MAX_SOURCES_PER_RUN):
    orch._get_db_conn = lambda: conn
    return orch._due_sources(limit)


# --- _due_sources ----------------------------------------------------------------------------


def test_the_due_query_reads_active_sources_whose_time_has_come(scheduler):
    conn = _Conn()
    assert _due(scheduler, conn) == []
    [(sql, params)] = conn.statements
    assert params is None
    assert sql.startswith(
        "SELECT id, org_name, careers_url, source_type, org_type, parser_hint, "
        "crawl_frequency_days, consecutive_failures, consecutive_nochange, last_crawled_at, "
        "next_run_at, status, last_crawl_status FROM sources"
    )
    assert "WHERE status = 'active' AND (next_run_at IS NULL OR next_run_at <= NOW())" in sql
    # Paused, pending and deleted sources are left out by status alone. There is no LIMIT, no
    # ORDER BY and no lock condition in SQL: ordering and the limit are applied in Python, and
    # a source whose crawl is still locked is refused later, by the run's begin.
    for absent in ("LIMIT", "ORDER BY", "crawl_locks", "deleted_at"):
        assert absent not in sql
    assert conn.factories == [RealDictCursor]
    assert conn.closed == 1


def test_no_due_source_builds_no_health_scorer(scheduler):
    _due(scheduler, _Conn())
    assert _Scorer.made == []


def test_priority_adds_overdue_days_capped_at_fifty_and_a_hundred_for_never_scheduled(scheduler):
    rows = [
        _row("a", next_run_at=NOW_UTC - timedelta(hours=48)),
        _row("b", next_run_at=None),
        _row("c", next_run_at=NOW_UTC - timedelta(days=400)),
        _row("d", next_run_at=NOW_UTC),
    ]
    _Scorer.scores = {"a": (5, 10.0), "b": (5, 0.0), "c": (8, 0.0), "d": (3, 50.0)}
    due = _due(scheduler, _Conn(rows))
    assert [(s["id"], s["priority_score"]) for s in due] == [
        ("c", pytest.approx(850.0)),  # 800 + overdue boost capped at 50
        ("b", pytest.approx(600.0)),  # 500 + 100 for a source never scheduled
        ("a", pytest.approx(503.0)),  # 500 + 2 days overdue + activity 10 * 0.1
        ("d", pytest.approx(305.0)),  # 300 + 0 + activity 50 * 0.1
    ]
    assert _Scorer.made == [scheduler.db_url]
    # Each source is scored once, by its id as text, from the row just read.
    assert [(sid, data["id"]) for sid, data in _Scorer.calls] == [
        ("a", "a"), ("b", "b"), ("c", "c"), ("d", "d")]
    assert all(isinstance(data, dict) for _, data in _Scorer.calls)


def test_each_due_source_keeps_its_row_and_gains_its_scores(scheduler):
    row = _row("a", next_run_at=NOW_UTC - timedelta(hours=1), org_type="un")
    _Scorer.scores = {"a": (6, 0.0)}
    [source] = _due(scheduler, _Conn([row]))
    assert {k: source[k] for k in row} == row
    assert source["health_score"] == 70.0
    assert source["priority"] == 6
    assert set(source) == set(row) | {"health_score", "priority", "priority_score"}


def _mixed_rows():
    # A low-priority source never scheduled outranks a medium one by score (410 > 400).
    _Scorer.scores = {"low": (3, 100.0), "mid": (4, 0.0), "top": (9, 0.0)}
    return [_row("low"), _row("mid", next_run_at=NOW_UTC), _row("top", next_run_at=NOW_UTC)]


def test_off_peak_order_is_the_priority_score(scheduler):
    due = _due(scheduler, _Conn(_mixed_rows()))
    assert [s["id"] for s in due] == ["top", "low", "mid"]


def test_peak_hours_move_low_priority_sources_behind_medium_ones(scheduler):
    _Clock.hour_now = 10
    due = _due(scheduler, _Conn(_mixed_rows()))
    assert [s["id"] for s in due] == ["top", "mid", "low"]


def test_the_limit_is_applied_after_ordering(scheduler):
    _Clock.hour_now = 10
    assert [s["id"] for s in _due(scheduler, _Conn(_mixed_rows()), limit=2)] == ["top", "mid"]
    assert _due(scheduler, _Conn(_mixed_rows()), limit=0) == []


def test_the_connection_is_closed_when_the_query_fails(scheduler):
    conn = _Conn(fail_on_execute=True)
    with pytest.raises(psycopg2.OperationalError):
        _due(scheduler, conn)
    assert conn.closed == 1


def test_get_due_sources_runs_off_the_loop_with_the_default_limit(scheduler):
    seen = []

    def due_sources(limit):
        import threading

        seen.append((limit, threading.current_thread() is threading.main_thread()))
        return [{"id": "x"}]

    scheduler._due_sources = due_sources
    assert asyncio.run(scheduler.get_due_sources()) == [{"id": "x"}]
    assert asyncio.run(scheduler.get_due_sources(limit=3)) == [{"id": "x"}]
    assert seen == [(MAX_SOURCES_PER_RUN, False), (3, False)]


# --- C-6: due sources chosen and ordered in SQL ----------------------------------------------


class _SourcesCursor(_Cursor):
    """Answers the due query as PostgreSQL would: the WHERE filter, then ORDER BY and LIMIT
    only when the statement asks for them."""

    def execute(self, sql, params=None):
        super().execute(sql, params)
        text = self.conn.statements[-1][0]
        rows = [dict(r) for r in self.conn.rows if r["status"] == "active"
                and (r["next_run_at"] is None or r["next_run_at"] <= NOW_UTC)]
        if "ORDER BY next_run_at NULLS FIRST, id" in text:
            rows.sort(key=lambda r: (r["next_run_at"] is not None,
                                     r["next_run_at"] or NOW_UTC, r["id"]))
        if text.endswith("LIMIT %s"):
            rows = rows[:params[0]]
        self.result = rows

    def fetchall(self):
        return self.result


class _SourcesConn(_Conn):
    def cursor(self, cursor_factory=None):
        self.factories.append(cursor_factory)
        return _SourcesCursor(self)


def _scored(rows, priority=5):
    _Scorer.scores = {r["id"]: (priority, 0.0) for r in rows}
    return rows


def test_c6_due_sources_come_never_scheduled_first_then_oldest_then_by_id(scheduler):
    hour_ago = NOW_UTC - timedelta(hours=1)
    rows = [
        _row("d", next_run_at=NOW_UTC),
        _row("c", next_run_at=hour_ago),
        _row("b", next_run_at=hour_ago),
        _row("z"),
        _row("y"),
        _row("a", next_run_at=NOW_UTC - timedelta(days=2)),
    ]
    _Scorer.scores = {"d": (10, 90.0), "c": (9, 0.0), "b": (1, 0.0), "z": (2, 0.0),
                      "y": (1, 0.0), "a": (3, 0.0)}
    conn = _SourcesConn(rows)
    due = _due(scheduler, conn)
    assert [s["id"] for s in due] == ["y", "z", "a", "b", "c", "d"]
    assert len(conn.statements) == 1
    assert conn.closed == 1


def test_c6_due_selection_scores_no_source_and_returns_the_plain_rows(scheduler):
    rows = _scored([_row("a"), _row("b", next_run_at=NOW_UTC)])
    due = _due(scheduler, _SourcesConn(rows))
    assert due == rows
    assert _Scorer.made == [] and _Scorer.calls == []


@pytest.mark.parametrize("hour", [0, 9, 12, 16, 17, 23])
def test_c6_the_time_of_day_does_not_change_the_order(scheduler, hour):
    _Clock.hour_now = hour
    rows = [_row("low"), _row("mid", next_run_at=NOW_UTC - timedelta(hours=1)),
            _row("top", next_run_at=NOW_UTC)]
    _Scorer.scores = {"low": (3, 100.0), "mid": (4, 0.0), "top": (9, 0.0)}
    due = _due(scheduler, _SourcesConn(rows))
    assert [s["id"] for s in due] == ["low", "mid", "top"]


def test_c6_at_most_twenty_due_sources_are_read_by_default(scheduler):
    rows = _scored([_row(f"s{n:02d}", next_run_at=NOW_UTC - timedelta(minutes=n))
                    for n in range(25)])
    conn = _SourcesConn(rows)
    scheduler._get_db_conn = lambda: conn
    due = asyncio.run(scheduler.get_due_sources())
    assert [s["id"] for s in due] == [f"s{n:02d}" for n in range(24, 4, -1)]
    [(_sql, params)] = conn.statements
    assert tuple(params) == (20,)


def test_c6_a_smaller_limit_is_applied_by_the_query(scheduler):
    rows = _scored([_row("b"), _row("a"), _row("c")])
    conn = _SourcesConn(rows)
    assert [s["id"] for s in _due(scheduler, conn, limit=2)] == ["a", "b"]
    assert tuple(conn.statements[0][1]) == (2,)
    assert _due(scheduler, _SourcesConn(rows), limit=0) == []


def test_c6_only_active_sources_that_are_due_are_chosen(scheduler):
    rows = _scored([
        _row("due", next_run_at=NOW_UTC),
        _row("new"),
        _row("later", next_run_at=NOW_UTC + timedelta(seconds=1)),
        _row("paused", status="paused"),
        _row("pending", status="pending_validation"),
        _row("deleted", status="deleted"),
    ])
    conn = _SourcesConn(rows)
    assert [s["id"] for s in _due(scheduler, conn)] == ["new", "due"]
    sql = conn.statements[0][0]
    assert "WHERE status = 'active' AND (next_run_at IS NULL OR next_run_at <= NOW())" in sql
    assert "crawl_locks" not in sql


# --- _get_db_conn ----------------------------------------------------------------------------


class _Connector:
    """psycopg2.connect stand-in: answers each call from a script of results or errors, then
    refuses every further call."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.outcomes:
            outcome = self.outcomes.pop(0)
        else:
            outcome = psycopg2.OperationalError("connection refused")
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


@pytest.fixture
def connecting(monkeypatch):
    state = {"lookups": [], "slept": [], "address": "10.255.255.7"}

    def getaddrinfo(host, port, family=0, kind=0, *args, **kwargs):
        state["lookups"].append((host, port, family))
        if state["address"] is None:
            raise socket.gaierror(socket.EAI_NONAME, "no such name")
        if state["address"] == "none":
            return []
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (state["address"], port))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(orchestrator.time, "sleep", lambda seconds: state["slept"].append(seconds))
    monkeypatch.delenv("PGSSLMODE", raising=False)
    return state


def _connect(monkeypatch, url, connector, **kwargs):
    monkeypatch.setattr(psycopg2, "connect", connector)
    orch = object.__new__(CrawlerOrchestrator)
    orch.db_url = url
    return orch._get_db_conn(**kwargs)


def test_an_address_url_is_used_as_written_once(monkeypatch, connecting):
    conn = object()
    url = "postgresql://app:secret@127.0.0.1:6432/aidjobs?sslmode=disable"
    assert _connect(monkeypatch, url, _Connector(conn)) is conn
    assert connecting["lookups"] == []
    assert connecting["slept"] == []


def test_connect_gets_the_dsn_and_the_timeout(monkeypatch, connecting):
    connector = _Connector(object())
    _connect(monkeypatch, "postgresql://app@127.0.0.1/db", connector, timeout=4)
    assert connector.calls == [{"dsn": "postgresql://app@127.0.0.1/db", "connect_timeout": 4}]
    connector = _Connector(object())
    _connect(monkeypatch, "postgresql://app@127.0.0.1/db", connector)
    assert connector.calls[0]["connect_timeout"] == 10


def test_a_host_name_is_tried_by_its_ipv4_address_first_then_as_written(monkeypatch, connecting):
    url = "postgresql://app:secret@db.internal.test:6432/aidjobs?application_name=crawl"
    connector = _Connector(psycopg2.OperationalError("x"), psycopg2.OperationalError("x"),
                           psycopg2.OperationalError("x"), "conn")
    assert _connect(monkeypatch, url, connector) == "conn"
    assert connecting["lookups"] == [("db.internal.test", 6432, socket.AF_INET)]
    # The URL is never rebuilt: the address goes to libpq as hostaddr beside it.
    assert connector.calls == [
        {"dsn": url, "hostaddr": "10.255.255.7", "connect_timeout": 10},
    ] * 3 + [{"dsn": url, "connect_timeout": 10}]


def test_a_successful_ipv4_lookup_is_not_logged_at_info(monkeypatch, connecting, caplog):
    """The crawl program opens a connection on every poll; this line must not flood INFO."""
    caplog.set_level(logging.DEBUG, logger="orchestrator")
    url = "postgresql://app@db.internal.test:6432/aidjobs"
    _connect(monkeypatch, url, _Connector("conn"))
    info = [r.getMessage() for r in caplog.records
            if r.name == "orchestrator" and r.levelno >= logging.INFO]
    assert not any("Resolved" in m and "IPv4" in m for m in info)
    debug = [r.getMessage() for r in caplog.records
             if r.name == "orchestrator" and r.levelno == logging.DEBUG]
    assert any("Resolved" in m and "IPv4" in m for m in debug)


def test_a_failed_ipv4_lookup_is_still_logged_at_warning(monkeypatch, connecting, caplog):
    caplog.set_level(logging.WARNING, logger="orchestrator")
    connecting["address"] = None
    url = "postgresql://app@db.internal.test:5432/db"
    _connect(monkeypatch, url, _Connector("conn"))
    warnings = [r.getMessage() for r in caplog.records
                if r.name == "orchestrator" and r.levelno >= logging.WARNING]
    assert any("Could not resolve" in m and "IPv4" in m for m in warnings)


def test_the_lookup_uses_the_default_port_for_a_url_without_one(monkeypatch, connecting):
    connector = _Connector("conn")
    url = "postgresql://app@db.internal.test/aidjobs"
    _connect(monkeypatch, url, connector)
    assert connecting["lookups"] == [("db.internal.test", 5432, socket.AF_INET)]
    assert connector.calls == [{"dsn": url, "hostaddr": "10.255.255.7", "connect_timeout": 10}]


@pytest.mark.parametrize("password", [
    "p%ss", "p@ss", "p:ss", "p/ss", "p+ss", "p ss", "p%25ss", "a%b@c:d/e+f g%25h",
])
def test_an_encoded_password_reaches_the_server_as_written_at_the_first_attempt(
    monkeypatch, connecting, password
):
    # Before S-1 the IPv4 URL was rebuilt with quote_plus on the still-encoded password, so a
    # "%" was encoded twice and the three IPv4 logins failed (2 s + 4 s of sleeps) before the
    # URL as written was tried. Fake passwords only.
    url = f"postgresql://app:{quote(password, safe='')}@db.internal.test:6432/aidjobs"
    connector = _Connector("conn")
    assert _connect(monkeypatch, url, connector) == "conn"
    [call] = connector.calls
    assert call == {"dsn": url, "hostaddr": "10.255.255.7", "connect_timeout": 10}
    assert connecting["slept"] == []
    # What libpq receives once psycopg2 merges the arguments (no connection is made).
    given = parse_dsn(make_dsn(**call))
    assert given["password"] == password
    assert (given["host"], given["hostaddr"], given["port"]) == (
        "db.internal.test", "10.255.255.7", "6432")
    assert given["user"] == "app" and given["dbname"] == "aidjobs"


def test_a_url_whose_port_cannot_be_read_is_tried_only_as_written(monkeypatch, connecting):
    # An unencoded "/" in the password: urllib reads its start as the port. libpq decides.
    url = "postgresql://app:ab/cd@db.internal.test:5432/db"
    connector = _Connector("conn")
    assert _connect(monkeypatch, url, connector) == "conn"
    assert connecting["lookups"] == []
    assert connector.calls == [{"dsn": url, "connect_timeout": 10}]


def test_the_url_shape_is_read_once_per_url(monkeypatch, connecting):
    orchestrator._url_shape.cache_clear()
    url = "postgresql://app@db.internal.test/aidjobs"
    for _ in range(3):
        _connect(monkeypatch, url, _Connector("conn"))
    info = orchestrator._url_shape.cache_info()
    assert (info.misses, info.hits) == (1, 2)


@pytest.mark.parametrize("address", [None, "none"])
def test_no_ipv4_address_means_only_the_url_as_written(monkeypatch, connecting, address):
    connecting["address"] = address
    url = "postgresql://app:secret@db.internal.test:5432/db"
    connector = _Connector("conn")
    assert _connect(monkeypatch, url, connector) == "conn"
    assert connector.calls == [{"dsn": url, "connect_timeout": 10}]


def test_an_ipv6_literal_is_still_looked_up_for_ipv4_first(monkeypatch, connecting):
    # urlparse strips the brackets, so the "already an address" check does not see them.
    connecting["address"] = None
    url = "postgresql://app:secret@[fd00::1]:5432/db"
    connector = _Connector("conn")
    _connect(monkeypatch, url, connector)
    assert connecting["lookups"] == [("fd00::1", 5432, socket.AF_INET)]
    assert connector.calls == [{"dsn": url, "connect_timeout": 10}]


@pytest.mark.parametrize(
    "url, env, looked_up",
    [
        ("postgresql://app:secret@db.internal.test/db?sslmode=verify-full", None, False),
        ("postgresql://app:secret@db.internal.test/db", "verify-full", False),
        ("postgresql://app:secret@db.internal.test/db?sslmode=disable", "verify-full", True),
        ("postgresql://app:secret@db.internal.test/db?sslmode=require", None, True),
    ],
)
def test_verify_full_in_the_url_or_the_environment_skips_the_lookup(
    monkeypatch, connecting, url, env, looked_up
):
    if env:
        monkeypatch.setenv("PGSSLMODE", env)
    connector = _Connector("conn")
    _connect(monkeypatch, url, connector)
    assert bool(connecting["lookups"]) is looked_up
    assert connector.calls[0]["dsn"] == url
    assert ("hostaddr" in connector.calls[0]) is looked_up


@pytest.mark.parametrize(
    "error",
    [
        psycopg2.OperationalError("connection refused"),
        psycopg2.OperationalError("could not connect: Network is unreachable"),
    ],
)
def test_operational_errors_are_retried_with_growing_sleeps_then_raised(monkeypatch, connecting,
                                                                        error):
    connector = _Connector(error, error, error)
    with pytest.raises(psycopg2.OperationalError) as raised:
        _connect(monkeypatch, "postgresql://app:secret@127.0.0.1/db", connector)
    assert raised.value is error
    assert len(connector.calls) == 3
    assert connecting["slept"] == [2, 4]


def test_a_later_attempt_that_connects_is_returned(monkeypatch, connecting):
    connector = _Connector(psycopg2.OperationalError("busy"), "conn")
    assert _connect(monkeypatch, "postgresql://app@127.0.0.1/db", connector) == "conn"
    assert connecting["slept"] == [2]


def test_an_unexpected_error_is_not_retried_on_the_same_url(monkeypatch, connecting):
    url = "postgresql://app:secret@db.internal.test:5432/db"
    first, second = ValueError("bad dsn"), ValueError("bad dsn again")
    connector = _Connector(first, second)
    with pytest.raises(ValueError) as raised:
        _connect(monkeypatch, url, connector)
    assert raised.value is second
    assert len(connector.calls) == 2  # once per URL
    assert connecting["slept"] == []


def test_retries_and_attempts_are_per_url(monkeypatch, connecting):
    connector = _Connector()
    with pytest.raises(psycopg2.OperationalError):
        _connect(monkeypatch, "postgresql://app@db.internal.test/db", connector, retries=2)
    assert len(connector.calls) == 4
    assert connecting["slept"] == [2, 2]


def test_zero_retries_raises_a_plain_error(monkeypatch, connecting):
    connector = _Connector()
    with pytest.raises(Exception, match="Database connection failed: Unknown error"):
        _connect(monkeypatch, "postgresql://app@127.0.0.1/db", connector, retries=0)
    assert connector.calls == []


def test_connection_failures_never_log_the_password(monkeypatch, connecting, caplog):
    url = "postgresql://app:hunter2-secret@db.internal.test:5432/db"
    error = psycopg2.OperationalError(f"could not connect to {url}")
    connector = _Connector(*([error] * 6))
    with caplog.at_level(logging.DEBUG, logger="orchestrator"):
        with pytest.raises(psycopg2.OperationalError):
            _connect(monkeypatch, url, connector)
    assert caplog.records
    assert "hunter2-secret" not in caplog.text


# --- crawl_source dispatch -------------------------------------------------------------------


class _Reader:
    def __init__(self, name, log, error=None):
        self.name, self.log, self.error = name, log, error

    async def crawl_source(self, source, run=None):
        self.log.append((self.name, source["source_type"], run, current_budget() is not None))
        if self.error:
            raise self.error
        return {"status": "ok", "message": "Found 1 jobs", "counts": {"found": 1}}


def _dispatcher(error=None):
    log = []
    orch = object.__new__(CrawlerOrchestrator)
    orch.html_crawler = _Reader("html", log, error)
    orch.rss_crawler = _Reader("rss", log, error)
    orch.api_crawler = _Reader("api", log, error)
    return orch, log


@pytest.mark.parametrize(
    "source_type, crawler",
    [("rss", "rss"), ("api", "api"), ("json", "api"), ("html", "html"), ("pdf", "html"),
     ("", "html")],
)
def test_each_source_type_goes_to_its_crawler_inside_a_budget(source_type, crawler):
    orch, log = _dispatcher()
    source = {"org_name": "Example", "careers_url": "https://x.example/",
              "source_type": source_type}
    result = asyncio.run(orch.crawl_source(source, run="run-handle"))
    assert log == [(crawler, source_type, "run-handle", True)]
    assert result["status"] == "ok"
    assert isinstance(result["duration_ms"], int) and result["duration_ms"] >= 0
    assert "refused" not in result
    assert current_budget() is None


def test_a_crawler_error_becomes_an_infra_failure_with_empty_counts():
    from app.failure_class import FAILURE_INFRA

    orch, _ = _dispatcher(RuntimeError("reader broke"))
    source = {"org_name": "Example", "careers_url": "https://x.example/", "source_type": "api"}
    result = asyncio.run(orch.crawl_source(source))
    assert result["status"] == "fail"
    assert result["message"] == "reader broke"
    assert result["counts"] == {"found": 0, "inserted": 0, "updated": 0, "skipped": 0}
    assert result["failure_class"] == FAILURE_INFRA
    assert isinstance(result["duration_ms"], int)
