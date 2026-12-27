"""End the open transaction of every database connection before it is closed, and reuse connections.

The backend opens a connection for each database call and closes it again. psycopg2 starts a
transaction at the first statement, so a call that only reads and then closes the connection
leaves that transaction open on the server. Closing it that way is harmless on a direct
connection (PostgreSQL rolls it back), but PgBouncer cannot reuse a server connection whose
client disconnected in the middle of a transaction: it closes it, and the next call pays for a new
TLS connection to the database. Rolling back first is exactly what the server would do, and
lets PgBouncer keep the connection (13 December 2026, measured on the server: a connect, query
and close took 74 ms without it, 6 ms with it, and 44 ms on a direct verified-TLS connection).

install() makes psycopg2.connect return connections of RollbackOnCloseConnection unless the
caller asks for another connection class. It also sets tcp_user_timeout (15 s) unless the caller
gave one, so the rollback in close() cannot wait for ever on a dead socket (the timeout only
counts data that was sent and not acknowledged, never the time a query takes).

Connection reuse (S-1, T6-15). Each call still logged in to the database (or to PgBouncer) once
per query. While AIDJOBS_DB_POOL is not "0", psycopg2.connect hands out a PooledConnection: a
stand-in for a real connection kept in a small pool in this process, so call sites do not change.
Its close() ends the open transaction, resets the session (DISCARD ALL and psycopg2's own
settings) and keeps the connection for the next caller with the same connect arguments.

- Budgets: each kind of work may hold at most BUDGETS[kind] pooled connections, idle or in use.
  The kind is "public" unless the code runs under budget("crawler") (the orchestrator's tasks) or
  uses_budget("catalogue") (the catalogue pass). A caller that finds its budget in use waits up to
  WAIT_TIMEOUT_S, then logs "[db_pool] wait timeout" and gets an ordinary connection, as before.
  A caller on the event loop's own thread never waits (that would stall every request): it gets
  an ordinary connection at once and logs "[db_pool] budget full on the event loop".
- At most IDLE_PER_BUDGET connections of a budget are kept idle; more are closed on return.
- A connection is closed for real when it is broken, the server sent it a message while it was
  idle (PgBouncer's or PostgreSQL's notice that it is ending the session), it is older than
  MAX_AGE_S, idle longer than MAX_IDLE_S, changed in a way the reset cannot undo, or after the
  process forked.
- Not pooled: connections with a caller's connection class (the database status check uses
  this to prove a fresh login), asynchronous connections, and arguments that cannot be compared.
- After close(), the handle and every cursor made from it are closed: a late use raises
  InterfaceError and can never reach the next caller's session.
- PgBouncer runs in session mode (infra/pgbouncer/pgbouncer.ini): a client connection keeps its
  server connection until it disconnects, so an idle pooled connection holds one of PgBouncer's
  14 (default_pool_size; reserve_pool_size 0; a client waits query_wait_timeout = 30 s for one).
  In use: at most 11 (the budgets). Idle: at most 6 (2 per budget), closed after MAX_IDLE_S. When
  the site is quiet that leaves 8 for ordinary connections (scripts, the status check, a full
  budget). PgBouncer resets a server connection with DISCARD ALL when its client leaves; the pool
  does the same on every return, because the client no longer leaves.

AIDJOBS_DB_POOL=0 turns off connection reuse only. Two changes made with the pool stay either way:
db_config caches the connection parameters, and the orchestrator connects with its URL as written
plus hostaddr.

Session state found in the application (December 2026): only SET LOCAL (ends with the
transaction) and one named cursor in title_facts_cache (closed by its with block and by the
rollback). No session-level SET, SET ROLE, LISTEN, temporary table, advisory lock, prepared
statement or per-connection type caster. DISCARD ALL covers all of these anyway.

The process role (S-3) lives here too, because every module that needs it already imports this
one: AIDJOBS_PROCESS_ROLE is "all" (the default: the website with the crawl scheduler inside it,
as before), "web" (the website alone) or "crawler" (the crawl program alone).
"""

import asyncio
import contextlib
import contextvars
import functools
import logging
import os
import threading
import time
import weakref

import psycopg2
import psycopg2.extensions as ext

logger = logging.getLogger(__name__)

_OPEN = (ext.TRANSACTION_STATUS_INTRANS, ext.TRANSACTION_STATUS_INERROR)
TCP_USER_TIMEOUT_MS = 15000
LIBPQ_WITH_TCP_USER_TIMEOUT = 120000  # libpq 12

POOL_SWITCH = "AIDJOBS_DB_POOL"
BUDGETS = {"public": 5, "crawler": 4, "catalogue": 2}
DEFAULT_BUDGET = "public"
WAIT_TIMEOUT_S = 0.05
IDLE_PER_BUDGET = 2
MAX_AGE_S = 600.0
MAX_IDLE_S = 120.0
REAP_EVERY_S = 30.0
SUMMARY_EVERY_S = 3600.0
# Only how long to wait for a login; a connection that already exists is the same either way.
_NOT_IN_KEY = ("connect_timeout",)

_budget = contextvars.ContextVar("aidjobs_db_budget", default=DEFAULT_BUDGET)
_getpid = os.getpid

ROLE_SWITCH = "AIDJOBS_PROCESS_ROLE"
ROLE_ALL = "all"
ROLE_WEB = "web"
ROLE_CRAWLER = "crawler"
PROCESS_ROLES = (ROLE_ALL, ROLE_WEB, ROLE_CRAWLER)


class ProcessRoleError(ValueError):
    """AIDJOBS_PROCESS_ROLE names no known role, or one this program cannot run."""


def process_role() -> str:
    """This process's role; unset or blank is "all". Read on every call (no restart needed in
    tests); an unknown value raises, so a process that checks it at startup fails clearly."""
    raw = os.getenv(ROLE_SWITCH) or ""
    value = raw.strip().lower()
    if not value:
        return ROLE_ALL
    if value not in PROCESS_ROLES:
        raise ProcessRoleError(
            f"{ROLE_SWITCH} must be one of {', '.join(PROCESS_ROLES)} (unset means all);"
            f" got {raw.strip()[:40]!r}"
        )
    return value


def end_open_transaction(conn) -> None:
    """Roll back the connection's open transaction, if any. Never raises."""
    try:
        if conn.closed == 0 and conn.get_transaction_status() in _OPEN:
            conn.rollback()
    except Exception as e:  # a broken connection is closed anyway
        logger.debug("[db_connect] rollback before close skipped (%s)", type(e).__name__)


class RollbackOnCloseConnection(ext.connection):
    def close(self):
        end_open_transaction(self)
        return super().close()


def pool_enabled() -> bool:
    return os.getenv(POOL_SWITCH, "").strip().lower() not in ("0", "false", "off", "no")


@contextlib.contextmanager
def budget(name: str):
    """Connections opened in this block use `name`, and so do asyncio tasks and asyncio.to_thread
    calls started from it (they copy the context). threading.Thread, executor.submit and
    run_in_executor do not: their work counts as public. Background tasks a crawl starts with
    asyncio (search projection and indexing, title-facts and landings refreshes) count against
    the crawler budget."""
    token = _budget.set(name)
    try:
        yield
    finally:
        _budget.reset(token)


def uses_budget(name: str):
    """Decorator form of budget()."""
    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with budget(name):
                return fn(*args, **kwargs)
        return wrapper
    return decorate


def current_budget() -> str:
    return _budget.get()


def _close_quietly(conn) -> None:
    try:
        conn.close()
    except Exception as e:
        logger.debug("[db_pool] close failed (%s)", type(e).__name__)


def _in_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _alive(conn) -> bool:
    """True when an idle connection can be lent again. poll() reads what the server sent while it
    was idle without a round trip, and fails when PgBouncer or the server has closed it. A server
    that ends the session with a message ("terminating connection", "server conn crashed?")
    leaves the connection looking open with the message stored as a notice; the reset clears the
    notices on return, so any notice now came unasked and the connection is not trusted."""
    try:
        if conn.closed:
            return False
        conn.poll()
        if conn.notices:
            return False
        return conn.closed == 0 and conn.get_transaction_status() == ext.TRANSACTION_STATUS_IDLE
    except Exception:
        return False


class _Entry:
    __slots__ = ("conn", "key", "budget", "born", "idle_since", "pid", "cursor_factory",
                 "encoding", "types")

    def __init__(self, conn, key, budget_name, now):
        self.conn, self.key, self.budget = conn, key, budget_name
        self.born = self.idle_since = now
        self.pid = _getpid()
        self.cursor_factory = getattr(conn, "cursor_factory", None)
        self.encoding = getattr(conn, "encoding", None)
        self.types = _type_counts(conn)


def _type_counts(conn):
    return tuple(len(getattr(conn, name, None) or ()) for name in ("string_types", "binary_types"))


def _datestyle_iso(conn) -> bool:
    """From what the server last reported (no round trip)."""
    return (conn.get_parameter_status("DateStyle") or "").startswith("ISO")


def _reset(conn, entry) -> bool:
    """Return the connection to a fresh session; False when it cannot be lent again."""
    try:
        if conn.closed:
            return False
        status = conn.get_transaction_status()
        if status in _OPEN:
            conn.rollback()
        elif status != ext.TRANSACTION_STATUS_IDLE:
            return False  # a query still running, or the connection is lost
        # psycopg2's own settings first, while no SET can be sent for them; then the server's.
        conn.autocommit = False
        conn.set_session(isolation_level="DEFAULT", readonly="DEFAULT", deferrable="DEFAULT")
        conn.autocommit = True
        with conn.cursor(cursor_factory=ext.cursor) as cur:
            cur.execute("DISCARD ALL")
            # psycopg2 sets DateStyle to ISO at login when the server's default is not ISO, and
            # parses dates that way; DISCARD ALL puts the default back.
            if not _datestyle_iso(conn):
                cur.execute("SET DATESTYLE TO 'ISO'")
        conn.autocommit = False
        if not _datestyle_iso(conn):
            return False
        conn.cursor_factory = entry.cursor_factory
        del conn.notices[:]
        del conn.notifies[:]
        # A changed client encoding or a registered type caster lives in psycopg2, not the server.
        if getattr(conn, "encoding", None) != entry.encoding or _type_counts(conn) != entry.types:
            return False
        return conn.closed == 0 and conn.get_transaction_status() == ext.TRANSACTION_STATUS_IDLE
    except Exception as e:
        logger.debug("[db_pool] reset failed (%s); the connection is closed", type(e).__name__)
        return False


class PooledConnection:
    """What psycopg2.connect returns while the pool is on. Everything but cursor(), close() and
    closed goes to the real connection. close() also closes every cursor made through it, and
    after close() the handle behaves like a closed connection, so a second close(), a late use or
    a kept cursor can never touch the next caller's session."""

    __slots__ = ("_conn", "_entry", "_pool", "_cursors", "__weakref__")

    def __init__(self, conn, entry, pool):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_entry", entry)
        object.__setattr__(self, "_pool", pool)
        object.__setattr__(self, "_cursors", weakref.WeakSet())

    def _live(self):
        conn = object.__getattribute__(self, "_conn")
        if conn is None:
            raise psycopg2.InterfaceError("connection already closed")
        return conn

    def __getattr__(self, name):
        return getattr(self._live(), name)

    def __setattr__(self, name, value):
        setattr(self._live(), name, value)

    @property
    def closed(self):
        conn = object.__getattribute__(self, "_conn")
        return 1 if conn is None else conn.closed

    def cursor(self, *args, **kwargs):
        cur = self._live().cursor(*args, **kwargs)
        object.__getattribute__(self, "_cursors").add(cur)
        return cur

    def close(self):
        pool = object.__getattribute__(self, "_pool")
        with pool._cond:  # two threads closing at once: only one gives the connection back
            conn = object.__getattribute__(self, "_conn")
            if conn is None:
                return
            object.__setattr__(self, "_conn", None)
        for cur in list(object.__getattribute__(self, "_cursors")):
            _close_quietly(cur)
        pool._give_back(self, conn, object.__getattribute__(self, "_entry"))

    def __enter__(self):
        self._live().__enter__()
        return self

    def __exit__(self, *exc):
        return self._live().__exit__(*exc)

    def __repr__(self):
        return f"<PooledConnection closed={self.closed}>"


class ConnectionPool:
    def __init__(self, budgets=None, *, wait_timeout=WAIT_TIMEOUT_S, max_age=MAX_AGE_S,
                 max_idle=MAX_IDLE_S, idle_per_budget=IDLE_PER_BUDGET,
                 summary_every=SUMMARY_EVERY_S, clock=time.monotonic, reaper=True):
        self.budgets = dict(budgets or BUDGETS)
        self.wait_timeout, self.max_age, self.max_idle = wait_timeout, max_age, max_idle
        self.idle_per_budget = idle_per_budget
        self.summary_every = summary_every
        self._clock = clock
        self._reaper_wanted = reaper
        self._fork_lock = threading.Lock()
        self._setup(_getpid())

    def _setup(self, pid):
        self._pid = pid
        self._cond = threading.Condition(threading.Lock())
        self._idle = {name: [] for name in self.budgets}
        self._borrowed = {name: weakref.WeakSet() for name in self.budgets}
        self._opening = {name: 0 for name in self.budgets}
        self._orphans = []  # connections inherited across a fork: never used, never closed
        self.totals = dict.fromkeys(("logins", "reuses", "wait_timeouts", "full_in_loop",
                                     "unpooled", "discarded"), 0)
        self._since = dict(self.totals)
        self._last_summary = self._clock()
        self._announced = False
        self._reaper_pid = None

    def _after_fork(self):
        """In a forked child: the parent's connections share its sockets, so they are kept but
        never used or closed (closing would end the parent's sessions)."""
        orphans = [e.conn for entries in self._idle.values() for e in entries] + self._orphans
        self._setup(_getpid())
        self._orphans = orphans

    def _check_pid(self):
        if self._pid != _getpid():
            with self._fork_lock:
                if self._pid != _getpid():
                    self._after_fork()

    def _count(self, name, n=1):
        self.totals[name] += n
        self._since[name] += n

    def _size_locked(self, name):
        return len(self._idle[name]) + len(self._borrowed[name]) + self._opening[name]

    def _expired(self, entry, now):
        return (now - entry.born >= self.max_age or now - entry.idle_since >= self.max_idle
                or entry.conn.closed)

    def _take_idle_locked(self, name, key, now, stale):
        idle = self._idle[name]
        for i in range(len(idle) - 1, -1, -1):  # the most recently used first
            entry = idle[i]
            if self._expired(entry, now):
                stale.append(idle.pop(i).conn)
            elif entry.key == key:
                return idle.pop(i)
        return None

    def _reap_locked(self, now, stale):
        for idle in self._idle.values():
            keep = [e for e in idle if not self._expired(e, now)]
            stale.extend(e.conn for e in idle if self._expired(e, now))
            idle[:] = keep

    def _summary_locked(self, now):
        if now - self._last_summary < self.summary_every:
            return None
        s = self._since
        line = (
            "[db_pool] summary: logins=%d reuses=%d wait_timeouts=%d full_in_loop=%d unpooled=%d "
            "discarded=%d in the last %.0f min; idle %s; in use %s"
            % (s["logins"], s["reuses"], s["wait_timeouts"], s["full_in_loop"], s["unpooled"],
               s["discarded"], (now - self._last_summary) / 60,
               "/".join(str(len(self._idle[n])) for n in self.budgets),
               "/".join(str(len(self._borrowed[n])) for n in self.budgets))
        )
        self._since = dict.fromkeys(self._since, 0)
        self._last_summary = now
        return line

    def _start_reaper(self):
        if not self._reaper_wanted or self._reaper_pid == self._pid:
            return
        self._reaper_pid = self._pid
        ref = weakref.ref(self)
        pid = self._pid

        def run():
            while True:
                time.sleep(REAP_EVERY_S)
                pool = ref()
                if pool is None or pool._pid != pid or _getpid() != pid:
                    return
                pool.reap()
                del pool

        threading.Thread(target=run, name="db-pool-reaper", daemon=True).start()

    def reap(self):
        """Close idle connections past their limits, and log the summary when it is due."""
        self._check_pid()
        stale = []
        with self._cond:
            now = self._clock()
            self._reap_locked(now, stale)
            self._count("discarded", len(stale))
            line = self._summary_locked(now)
        for conn in stale:
            _close_quietly(conn)
        if line:
            logger.info(line)

    def borrow(self, key, name, open_new):
        """A pooled connection for `key` in budget `name`; open_new() makes a real one."""
        self._check_pid()
        if name not in self.budgets:
            name = DEFAULT_BUDGET
        limit = self.budgets[name]
        deadline = None
        while True:
            stale, entry, handle, reserved, in_loop, announce = [], None, None, False, False, False
            with self._cond:
                if not self._announced:
                    self._announced = announce = True
                    self._start_reaper()
                while True:
                    now = self._clock()
                    entry = self._take_idle_locked(name, key, now, stale)
                    if entry is not None:
                        handle = PooledConnection(entry.conn, entry, self)
                        self._borrowed[name].add(handle)
                        break
                    if self._size_locked(name) < limit:
                        self._opening[name] += 1
                        reserved = True
                        break
                    if self._idle[name]:  # room taken by idle connections for other arguments
                        stale.append(self._idle[name].pop(0).conn)
                        continue
                    if _in_event_loop():  # waiting here would stall every request
                        in_loop = True
                        self._count("full_in_loop")
                        self._count("unpooled")
                        break
                    waited = time.monotonic()
                    if deadline is None:
                        deadline = waited + self.wait_timeout
                    if waited >= deadline:
                        self._count("wait_timeouts")
                        self._count("unpooled")
                        break
                    self._cond.wait(min(deadline - waited, 0.05))
                self._count("discarded", len(stale))
                line = self._summary_locked(now)
            if announce:
                logger.info(
                    "[db_pool] on: budgets %s; at most %d idle each; wait %.0f ms; "
                    "max age %.0f s; idle %.0f s",
                    ", ".join(f"{n}={b}" for n, b in self.budgets.items()),
                    self.idle_per_budget, self.wait_timeout * 1000, self.max_age, self.max_idle,
                )
            for conn in stale:
                _close_quietly(conn)
            if line:
                logger.info(line)
            if handle is not None:
                if _alive(entry.conn):
                    with self._cond:
                        self._count("reuses")
                    return handle
                object.__setattr__(handle, "_conn", None)
                with self._cond:
                    self._borrowed[name].discard(handle)
                    self._count("discarded")
                    self._cond.notify_all()
                _close_quietly(entry.conn)
                continue
            if reserved:
                return self._open(name, key, open_new)
            if in_loop:
                logger.warning(
                    "[db_pool] budget full on the event loop: the %s budget (%d) is in use; "
                    "opening an unpooled connection without waiting", name, limit,
                )
            else:
                logger.warning(
                    "[db_pool] wait timeout: the %s budget (%d) stayed in use for %.0f ms; "
                    "opening an unpooled connection", name, limit, self.wait_timeout * 1000,
                )
            return open_new()

    def _open(self, name, key, open_new):
        try:
            conn = open_new()
        except BaseException:
            with self._cond:
                self._opening[name] -= 1
                self._cond.notify_all()
            raise
        entry = _Entry(conn, key, name, self._clock())
        handle = PooledConnection(conn, entry, self)
        with self._cond:
            self._opening[name] -= 1
            self._borrowed[name].add(handle)
            self._count("logins")
        return handle

    def _give_back(self, handle, conn, entry):
        if entry.pid != _getpid():
            # Borrowed before a fork: its socket belongs to the parent as well.
            self._check_pid()
            with self._cond:
                self._orphans.append(conn)
            return
        self._check_pid()
        keep = pool_enabled() and _reset(conn, entry)
        closing = []
        with self._cond:
            self._borrowed[entry.budget].discard(handle)
            now = self._clock()
            if keep and now - entry.born < self.max_age:
                entry.idle_since = now
                idle = self._idle[entry.budget]
                idle.append(entry)
                # Each idle connection holds a PgBouncer server connection (session mode).
                while len(idle) > self.idle_per_budget:
                    closing.append(idle.pop(0).conn)  # the least recently used
            else:
                closing.append(conn)
            self._count("discarded", len(closing))
            self._cond.notify_all()
        for each in closing:
            _close_quietly(each)

    def stats(self):
        with self._cond:
            return {
                **self.totals,
                "idle": {n: len(v) for n, v in self._idle.items()},
                "in_use": {n: len(v) for n, v in self._borrowed.items()},
            }

    def close_idle(self):
        """Close every idle connection (tests and shutdown)."""
        with self._cond:
            stale = [e.conn for idle in self._idle.values() for e in idle]
            for idle in self._idle.values():
                idle.clear()
        for conn in stale:
            _close_quietly(conn)


POOL = ConnectionPool()

if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=lambda: POOL._check_pid())


def _pool_key(args, kwargs):
    """The exact connect arguments, or None when they cannot be compared."""
    key = (args, tuple(sorted((k, v) for k, v in kwargs.items() if k not in _NOT_IN_KEY)))
    try:
        hash(key)
    except TypeError:
        return None
    return key


def wrap(real, pool=None):
    """psycopg2.connect with rollback on close, a tcp_user_timeout and (unless off) reuse.

    AIDJOBS_DB_POOL=0 turns off reuse only; db_config's parameter cache and the orchestrator's
    hostaddr connect stay."""

    @functools.wraps(real)
    def connect(*args, **kwargs):
        poolable = (
            len(args) < 2
            and kwargs.get("connection_factory") is None
            and not kwargs.get("async")
            and not kwargs.get("async_")
        )
        if len(args) < 2 and kwargs.get("connection_factory") is None:
            kwargs["connection_factory"] = RollbackOnCloseConnection
        given_in_dsn = bool(args) and "tcp_user_timeout" in str(args[0])
        if (psycopg2.__libpq_version__ >= LIBPQ_WITH_TCP_USER_TIMEOUT
                and "tcp_user_timeout" not in kwargs and not given_in_dsn):
            kwargs["tcp_user_timeout"] = TCP_USER_TIMEOUT_MS
        if not poolable or not pool_enabled():
            return real(*args, **kwargs)
        key = _pool_key(args, kwargs)
        if key is None:
            return real(*args, **kwargs)
        return (pool or POOL).borrow(key, current_budget(), lambda: real(*args, **kwargs))

    connect._rollback_on_close = True
    return connect


def install() -> bool:
    """Wrap psycopg2.connect once. Returns True when it was installed by this call."""
    real = psycopg2.connect
    if getattr(real, "_rollback_on_close", False):
        return False
    psycopg2.connect = wrap(real)
    return True
