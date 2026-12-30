"""The crawl program (S-4): the crawl scheduler, the admin's crawl requests and a heartbeat, in a
process of its own that runs as AIDJOBS_PROCESS_ROLE=crawler.

    AIDJOBS_PROCESS_ROLE=crawler python crawl_worker.py

Production starts it from infra/lightsail/aidjobs-crawler.service (S-5), while the website runs as
role web; this program is then the only one that crawls. The website never loads this module.
Runbook and undo: docs/runbooks/crawler-cutover.md.

What it does:

- Scheduler: the orchestrator's own (start/stop), unchanged. Its rounds wait for the scheduler
  lease (S-2), held as holder_role "crawler"; every crawl it finishes writes a catalogue signal
  for the website (S-3). Without the catalogue_signals table the orchestrator refuses to start
  in this role, and the program exits 3.
- Crawl requests: the website in role web queues crawl-now and blank-description enrich as
  crawl_requests rows (S-3). While this process holds the lease, each queued row is claimed
  (FOR UPDATE SKIP LOCKED, oldest first), marked running and started as role all's crawl-now
  route starts it; it is closed as done or failed from its run's own result in crawl_logs, or at
  once as failed with the reason when the start is refused. A row an earlier program left running
  without a run is queued again; finished rows are kept REQUEST_KEEP_DAYS days. The request
  holder is the scheduler lease holder id plus a per-run random suffix, so a leftover row from a
  previous run that reused the same host:pid:boot is queued again; a claim of this run stays
  excluded. Inside a claim batch the lease is checked again before each claim.
- Heartbeat: the lease row's renewed_at, renewed every minute by the orchestrator, is the
  heartbeat the website reads. Here every HEARTBEAT_SECONDS the program checks that its tasks
  still run (a dead one ends it with exit 1, so the service manager restarts it), pings systemd's
  watchdog when NOTIFY_SOCKET is set, and logs a status line every HEARTBEAT_LOG_SECONDS.
  Under the installed aidjobs-crawler unit it also stops cleanly (exit 0) once the repository's
  infra/lightsail/aidjobs-crawler.service is gone, as after a git revert of S-5.
- Stop: on SIGTERM or SIGINT it takes no new request, lets a request being started finish (at
  most REQUEST_DRAIN_SECONDS), stops the orchestrator (its crawls end as interrupted within its
  shutdown deadline and the lease is released), settles the requests whose runs ended and exits 0.
  The whole stop takes at most about a minute.

Exit codes: 0 stopped, 1 failed (a task died or the start raised), 2 refused (role or settings),
3 the scheduler did not start.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import signal
import socket
import sys
import time
from functools import partial
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import psycopg2
import psycopg2.errors
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor

from app import db_connect, log_safety
from app.log_safety import REQUEST_ID, redact_exception

logger = logging.getLogger("crawl_worker")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NOT_STARTED = 3

REQUEST_KINDS = ("crawl", "enrich")
REQUEST_POLL_SECONDS = 15.0
# Claimed and started per check; a full batch is followed at once by the next.
REQUEST_BATCH = 10
REQUEST_NO_TABLE_POLL_SECONDS = 300.0
REQUEST_RETRY_MAX_SECONDS = 300.0
REQUEST_ERROR_EVERY_SECONDS = 3600.0
REQUEST_KEEP_DAYS = 30
REQUEST_PRUNE_EVERY_SECONDS = 3600.0
REQUEST_CONNECT_TIMEOUT = 5
# A start takes the source's lock in one short transaction; the crawl itself runs in the
# background, so a request being started is normally done in well under a second.
REQUEST_DRAIN_SECONDS = 10.0
SETTLE_TIMEOUT_SECONDS = 10.0
HEARTBEAT_SECONDS = 30.0
HEARTBEAT_LOG_SECONDS = 1800.0
UNIT_NAME = "aidjobs-crawler.service"
UNIT_FILE = Path(__file__).resolve().parents[2] / "infra" / "lightsail" / UNIT_NAME
CGROUP_FILE = Path("/proc/self/cgroup")

PENDING = "pending_validation"

# Stored in crawl_requests.result and shown to the admin: our own words, never exception text.
SOURCE_GONE = "Not started: the source no longer exists."
SOURCE_DELETED = (
    "Not started: this source is deleted. Add it again with the same careers URL to restore it."
)
SOURCE_PENDING = "Not started: this source is pending validation; activate it first."
SOURCE_LOCKED = "Not started: the source is locked by another run that could not be found."
START_FAILED = (
    "Not started: the crawl program could not start this request; see the crawl program's log."
)
UNKNOWN_KIND = "Not started: unknown request kind."
ENRICH_REFUSALS = {
    "quiet": (
        "Not started: wait at least one hour after the last UNICEF crawl or enrich before"
        " opening job pages again (Sites WAF volume)."
    ),
    "not_unicef": "Not started: blank-description enrich is only available for jobs.unicef.org.",
    "pending": SOURCE_PENDING,
    "deleted": SOURCE_DELETED,
    "missing": SOURCE_GONE,
}

_TIMEOUTS_SQL = "SET LOCAL statement_timeout = '15s'; SET LOCAL lock_timeout = '5s'"

# Oldest first; a row another transaction is claiming is skipped, never waited for or doubled.
_CLAIM_SQL = """
    WITH picked AS (
        SELECT id FROM crawl_requests
        WHERE status = 'queued'
        ORDER BY requested_at, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    UPDATE crawl_requests r
    SET status = 'running', picked_at = now(), picked_by = %(picked_by)s
    FROM picked
    WHERE r.id = picked.id
    RETURNING r.id::text, r.source_id::text, r.kind, r.requested_by
"""

# The run may already be gone (its source deleted): run_id then stays empty.
_ATTACH_SQL = """
    UPDATE crawl_requests
    SET run_id = (SELECT id FROM crawl_logs WHERE id = %(run_id)s::uuid)
    WHERE id = %(id)s::uuid AND status = 'running'
"""

_CLOSE_SQL = """
    UPDATE crawl_requests
    SET status = %(status)s, finished_at = now(), result = %(result)s
    WHERE id = %(id)s::uuid AND status = 'running'
"""

# A request follows its run: ok and warn are done, fail and interrupted are failed. The run's
# message is the orchestrator's stored message, already masked where it holds error text.
_SETTLE_SQL = """
    UPDATE crawl_requests r
    SET status = CASE WHEN l.status IN ('ok', 'warn') THEN 'done' ELSE 'failed' END,
        finished_at = now(),
        result = left(coalesce(l.status, 'unknown') || ': ' || coalesce(l.message, ''), 2000)
    FROM crawl_logs l
    WHERE r.status = 'running' AND r.run_id = l.id AND l.status IS DISTINCT FROM 'running'
    RETURNING r.id::text, r.status
"""

# Claimed by an earlier program that ended before its start was recorded. Only the lease holder
# serves requests, so no live program is still starting these. picked_by is this run's holder
# (lease holder id plus a per-run suffix), so a leftover row from a previous run with the same
# host:pid:boot is queued again, and a still-in-progress claim of this run is left alone.
_REQUEUE_SQL = """
    UPDATE crawl_requests
    SET status = 'queued', picked_at = NULL, picked_by = NULL
    WHERE status = 'running' AND run_id IS NULL
      AND (picked_by IS NULL OR picked_by <> %(picked_by)s)
    RETURNING id::text
"""

_PRUNE_SQL = """
    DELETE FROM crawl_requests
    WHERE status IN ('done', 'failed', 'cancelled')
      AND finished_at < now() - make_interval(days => %(days)s)
"""

# The admin crawl-now route's columns: the orchestrator gets the same source either way.
_SOURCE_SQL = """
    SELECT id::text AS id, org_name, careers_url, source_type, org_type,
           parser_hint, crawl_frequency_days, consecutive_failures,
           consecutive_nochange, status, last_crawl_status
    FROM sources
    WHERE id = %(id)s::uuid
"""


class CrawlRequest(NamedTuple):
    id: str
    source_id: str
    kind: str
    requested_by: str


class RefusedToStart(Exception):
    """The role or the settings do not allow this program to run."""


def program_settings() -> str:
    """The database URL, when this process may run the crawl program."""
    try:
        role = db_connect.process_role()
    except db_connect.ProcessRoleError as e:
        raise RefusedToStart(str(e)) from None
    if role != db_connect.ROLE_CRAWLER:
        raise RefusedToStart(
            f"{db_connect.ROLE_SWITCH}={role}: the crawl program runs only as"
            f" {db_connect.ROLE_CRAWLER} (the website runs as all or web)"
        )
    db_url = os.getenv("AIDJOBS_DB_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        raise RefusedToStart("no database: set AIDJOBS_DB_URL (or DATABASE_URL)")
    return db_url


def _build_orchestrator(db_url: str):
    # Imported here, after load_dotenv: the orchestrator reads its settings when imported.
    import orchestrator

    return orchestrator.get_orchestrator(db_url)


def _refusal(source: Optional[dict]) -> Optional[str]:
    if source is None:
        return SOURCE_GONE
    if source.get("status") == "deleted":
        return SOURCE_DELETED
    if source.get("status") == PENDING:
        return SOURCE_PENDING
    return None


def _retry_delay(failures: int) -> float:
    return min(REQUEST_POLL_SECONDS * 2 ** min(max(failures - 1, 0), 16),
               REQUEST_RETRY_MAX_SECONDS)


def _apply_write(cur, request_id: str, write: tuple) -> None:
    if write[0] == "attach":
        cur.execute(_ATTACH_SQL, {"id": request_id, "run_id": write[1]})
    else:
        cur.execute(_CLOSE_SQL, {"id": request_id, "status": write[1], "result": write[2][:2000]})


def sd_notify(message: str) -> bool:
    """Tell systemd `message` (READY=1, WATCHDOG=1, STOPPING=1) when it asked to be told."""
    address = os.getenv("NOTIFY_SOCKET", "")
    if not address or not hasattr(socket, "AF_UNIX"):
        return False
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(message.encode(), address)
        return True
    except OSError:
        return False


def installed_unit_file(cgroup: Path = CGROUP_FILE) -> Optional[Path]:
    """The repository's unit file when this process runs inside the aidjobs-crawler unit."""
    try:
        lines = cgroup.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        if UNIT_NAME in line.split(":", 2)[-1].split("/"):
            return UNIT_FILE
    return None


def _gone(path: Path) -> bool:
    try:
        path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False  # unreadable is not gone
    return False


def _hand_to_loop(loop, on_stop, signum, _frame) -> None:
    loop.call_soon_threadsafe(on_stop, signum)


def install_stop_handlers(loop, on_stop: Callable[[int], None]) -> Callable[[], None]:
    """Call on_stop(signum) in the loop on SIGTERM and SIGINT; returns the undo. The loop's own
    handlers where it has them (Unix), else signal handlers (Windows)."""
    undo = []
    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(signum, on_stop, signum)
            undo.append(partial(loop.remove_signal_handler, signum))
            continue
        except (NotImplementedError, RuntimeError):
            pass
        try:
            previous = signal.signal(signum, partial(_hand_to_loop, loop, on_stop))
        except ValueError:  # not the main thread
            logger.warning("[crawl_worker] %s not handled here", signal.Signals(signum).name)
            continue
        undo.append(partial(signal.signal, signum, previous))

    def restore() -> None:
        for step in reversed(undo):
            step()

    return restore


class CrawlWorker:
    def __init__(self, db_url: str, orch=None, *, handle_signals: bool = True,
                 unit_file: Optional[Path] = None):
        self.db_url = db_url
        self.unit_file = unit_file
        self.orch = orch
        self.handle_signals = handle_signals
        self.failure: Optional[str] = None
        self.served = 0
        self._stop = asyncio.Event()
        self._serving = False
        self._pending: dict = {}
        self._last_prune: Optional[float] = None
        self._consumer_task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        # Created once per instance: a restart that reuses host:pid:boot must not match leftover
        # running rows from the previous process. The scheduler lease holder_id is unchanged.
        self._holder_suffix = secrets.token_hex(8)

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    @property
    def holder(self) -> str:
        return f"{self.orch._lease_holder.holder_id}:{self._holder_suffix}"

    async def run(self) -> int:
        restore = None
        if self.handle_signals:
            restore = install_stop_handlers(asyncio.get_running_loop(), self.request_stop)
        try:
            return await self._run()
        finally:
            if restore is not None:
                restore()

    async def _run(self) -> int:
        if self.orch is None:
            self.orch = _build_orchestrator(self.db_url)
        try:
            await self.orch.start()
        except Exception as e:
            logger.error("[crawl_worker] could not start: %s", redact_exception(e))
            return EXIT_FAILED
        if not self.orch.running:
            logger.error("[crawl_worker] the crawl scheduler did not start (see the orchestrator's"
                         " log above); the crawl program exits")
            return EXIT_NOT_STARTED
        with db_connect.budget("crawler"):
            self._consumer_task = asyncio.ensure_future(self.request_loop())
            self._heartbeat_task = asyncio.ensure_future(self.heartbeat_loop())
        logger.info("[crawl_worker] crawl program started as %s (role %s)", self.holder,
                    db_connect.ROLE_CRAWLER)
        sd_notify("READY=1")
        await self._stop.wait()
        return await self.shutdown()

    def request_stop(self, signum: Optional[int] = None) -> None:
        what = signal.Signals(signum).name if signum is not None else "stop requested"
        if self.stopping:
            logger.info("[crawl_worker] %s again: already stopping", what)
            return
        logger.info("[crawl_worker] %s: stopping", what)
        self._stop.set()

    async def _pause(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    # --- crawl requests ---------------------------------------------------------------------

    async def request_loop(self) -> None:
        failures = 0
        no_table = False
        last_error: Optional[float] = None
        while not self.stopping:
            await self.orch._wait_for_lease()
            if self.stopping:
                break
            prune = (self._last_prune is None
                     or time.monotonic() - self._last_prune >= REQUEST_PRUNE_EVERY_SECONDS)
            try:
                taken = await self.serve_requests_once(prune)
            except psycopg2.errors.UndefinedTable:
                if not no_table:
                    logger.error(
                        "[crawl_worker] no crawl_requests table (S-2): crawl requests are not"
                        " served; looked for again every %g s", REQUEST_NO_TABLE_POLL_SECONDS,
                    )
                    no_table = True
                await self._pause(REQUEST_NO_TABLE_POLL_SECONDS)
                continue
            except Exception as e:
                failures += 1
                delay = _retry_delay(failures)
                now = time.monotonic()
                if failures == 1:
                    logger.warning("[crawl_worker] crawl request check failed: %s; retried in %g s",
                                   redact_exception(e), delay)
                elif delay >= REQUEST_RETRY_MAX_SECONDS and (
                        last_error is None or now - last_error >= REQUEST_ERROR_EVERY_SECONDS):
                    last_error = now
                    logger.error(
                        "[crawl_worker] crawl request checks keep failing (%d in a row, last: %s);"
                        " retried every %g s", failures, redact_exception(e), delay,
                    )
                await self._pause(delay)
                continue
            if no_table:
                no_table = False
                logger.info("[crawl_worker] crawl_requests table found; serving crawl requests")
            if failures:
                logger.info("[crawl_worker] crawl request checks work again after %d failure(s)",
                            failures)
                failures, last_error = 0, None
            if prune:
                self._last_prune = time.monotonic()
            if taken < REQUEST_BATCH:
                await self._pause(REQUEST_POLL_SECONDS)

    async def serve_requests_once(self, prune: bool = False) -> int:
        """Settle what ended, then claim and start up to REQUEST_BATCH requests; how many."""
        self._serving = True
        try:
            await self._settle(prune=prune, requeue=True)
            taken = 0
            while taken < REQUEST_BATCH and not self.stopping:
                # The request loop waited for the lease once; recheck before each claim so a
                # lost lease does not keep claiming. A row already claimed may finish starting.
                # "held" is orchestrator.LEASE_HELD; "no_table" leaves the gate open (S-2).
                if self.orch._lease_state not in ("held", "no_table"):
                    break
                request = await asyncio.to_thread(self._transaction, self._claim)
                if request is None:
                    break
                taken += 1
                await self._serve(request)
            return taken
        finally:
            self._serving = False

    def _claim(self, cur) -> Optional[CrawlRequest]:
        cur.execute(_CLAIM_SQL, {"picked_by": self.holder})
        row = cur.fetchone()
        return CrawlRequest(*row) if row else None

    def _load_source(self, source_id: str) -> Optional[dict]:
        def load(cur):
            cur.execute(_SOURCE_SQL, {"id": source_id})
            row = cur.fetchone()
            return dict(row) if row else None

        return self._transaction(load, dict_rows=True)

    async def _serve(self, request: CrawlRequest) -> None:
        token = REQUEST_ID.set(f"crawl-request-{request.id[:8]}")
        try:
            write = await self._start(request)
            await self._record(request.id, write)
            self.served += 1
        finally:
            REQUEST_ID.reset(token)

    async def _start(self, request: CrawlRequest) -> tuple:
        """("attach", run id) for a run started or joined, else ("close", "failed", reason)."""
        if request.kind not in REQUEST_KINDS:
            return ("close", "failed", UNKNOWN_KIND)
        try:
            source = await asyncio.to_thread(self._load_source, request.source_id)
            refusal = _refusal(source)
            if refusal is not None:
                return ("close", "failed", refusal)
            if request.kind == "crawl":
                run_id, started = await self.orch.start_manual_run(dict(source))
                if run_id is None:
                    # As the admin route: it may have turned pending since the check above.
                    now = await asyncio.to_thread(self._load_source, request.source_id)
                    pending = now is not None and now.get("status") == PENDING
                    return ("close", "failed", SOURCE_PENDING if pending else SOURCE_LOCKED)
            else:
                run_id, started, reason = await self.orch.start_manual_enrich_run(dict(source))
                if run_id is None:
                    return ("close", "failed", ENRICH_REFUSALS.get(reason, SOURCE_LOCKED))
        except Exception as e:
            logger.error("[crawl_worker] crawl request %s (%s) could not be started: %s",
                         request.id, request.kind, redact_exception(e))
            return ("close", "failed", START_FAILED)
        logger.info("[crawl_worker] crawl request %s (%s for %s, by %s): %s run %s", request.id,
                    request.kind, source.get("org_name"), request.requested_by,
                    "started" if started else "joined the running", run_id)
        return ("attach", str(run_id))

    async def _record(self, request_id: str, write: tuple) -> None:
        try:
            await asyncio.to_thread(self._transaction,
                                    partial(_apply_write, request_id=request_id, write=write))
        except Exception as e:
            self._pending[request_id] = write
            logger.warning("[crawl_worker] crawl request %s not updated (%s); retried with the"
                           " next check", request_id, redact_exception(e))
            return
        if write[0] == "close":
            logger.info("[crawl_worker] crawl request %s failed: %s", request_id, write[2])

    async def _settle(self, prune: bool, requeue: bool) -> None:
        """Write what could not be written before, close the requests whose runs ended, queue
        again what an earlier program left half started, prune old rows; one transaction."""
        pending = dict(self._pending)
        settled, requeued, pruned = await asyncio.to_thread(
            self._transaction, partial(self._settle_once, pending, prune, requeue)
        )
        for request_id, write in pending.items():
            if self._pending.get(request_id) is write:
                del self._pending[request_id]
        if settled:
            done = sum(1 for _id, status in settled if status == "done")
            logger.info("[crawl_worker] %d crawl request(s) finished (%d done, %d failed)",
                        len(settled), done, len(settled) - done)
        if requeued:
            logger.warning(
                "[crawl_worker] %d crawl request(s) left running without a run by an earlier"
                " crawl program queued again", len(requeued),
            )
        if pruned:
            logger.info("[crawl_worker] %d finished crawl request(s) older than %d days removed",
                        pruned, REQUEST_KEEP_DAYS)

    def _settle_once(self, pending: dict, prune: bool, requeue: bool, cur) -> tuple:
        for request_id, write in pending.items():
            _apply_write(cur, request_id, write)
        cur.execute(_SETTLE_SQL)
        settled = cur.fetchall()
        requeued = []
        if requeue:
            cur.execute(_REQUEUE_SQL, {"picked_by": self.holder})
            requeued = cur.fetchall()
        pruned = 0
        if prune:
            cur.execute(_PRUNE_SQL, {"days": REQUEST_KEEP_DAYS})
            pruned = max(cur.rowcount, 0)
        return settled, requeued, pruned

    def _transaction(self, work, dict_rows: bool = False):
        """work(cursor) in one short transaction on its own connection (a worker thread)."""
        conn = self.orch._get_db_conn(retries=1, timeout=REQUEST_CONNECT_TIMEOUT)
        try:
            factory = {"cursor_factory": RealDictCursor} if dict_rows else {}
            with conn.cursor(**factory) as cur:
                cur.execute(_TIMEOUTS_SQL)
                result = work(cur)
            conn.commit()
            return result
        except BaseException:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            conn.close()

    # --- heartbeat --------------------------------------------------------------------------

    async def heartbeat_loop(self) -> None:
        last_line = time.monotonic()
        missing = 0
        while not self.stopping:
            dead = self._dead_task()
            if dead is not None:
                self.failure = dead
                logger.error("[crawl_worker] %s; the crawl program stops (exit %d)", dead,
                             EXIT_FAILED)
                self.request_stop()
                return
            # Two reads in a row, so a moment inside a git checkout does not end the program.
            missing = missing + 1 if self.unit_file is not None and _gone(self.unit_file) else 0
            if missing >= 2:
                logger.warning("[crawl_worker] %s is gone from the repository; the crawl"
                               " program stops and releases the scheduler lease", UNIT_NAME)
                self.request_stop()
                return
            sd_notify("WATCHDOG=1")
            if time.monotonic() - last_line >= HEARTBEAT_LOG_SECONDS:
                last_line = time.monotonic()
                logger.info(
                    "[crawl_worker] alive: scheduler lease %s, %d crawl(s) in flight,"
                    " %d crawl request(s) served since start",
                    self.orch._lease_state or "not yet checked", len(self.orch._tasks),
                    self.served,
                )
            await self._pause(HEARTBEAT_SECONDS)

    def _dead_task(self) -> Optional[str]:
        # The lease task may end by itself (no scheduler_lease table: the gate stays open).
        checks = (("scheduler", self.orch._scheduler_task, False),
                  ("daily pass", self.orch._daily_task, False),
                  ("recovery", self.orch._recovery_task, False),
                  ("scheduler lease", self.orch._lease_task, True),
                  ("crawl request", self._consumer_task, False))
        for name, task, may_end in checks:
            if task is None or not task.done():
                continue
            if task.cancelled():
                return f"the {name} task was cancelled"
            failure = task.exception()
            if failure is not None:
                return f"the {name} task failed ({redact_exception(failure)})"
            if not may_end:
                return f"the {name} task ended"
        return None

    # --- stop -------------------------------------------------------------------------------

    async def shutdown(self) -> int:
        self._stop.set()
        heartbeat = self._heartbeat_task
        if heartbeat is not None and not heartbeat.done():
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)
        sd_notify("STOPPING=1")
        logger.info("[crawl_worker] stopping: no new crawl requests; running crawls are"
                    " interrupted and the scheduler lease released")
        consumer = self._consumer_task
        if consumer is not None and not consumer.done():
            if self._serving:
                await asyncio.wait({consumer}, timeout=REQUEST_DRAIN_SECONDS)
                if not consumer.done():
                    logger.warning(
                        "[crawl_worker] a crawl request was still being started after %g s;"
                        " left running, the next start queues it again", REQUEST_DRAIN_SECONDS,
                    )
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
        try:
            await self.orch.stop()
        except Exception as e:
            self.failure = self.failure or "the orchestrator did not stop cleanly"
            logger.error("[crawl_worker] stopping the orchestrator failed: %s",
                         redact_exception(e))
        try:
            await asyncio.wait_for(self._settle(prune=False, requeue=False),
                                   SETTLE_TIMEOUT_SECONDS)
        except Exception as e:
            logger.warning("[crawl_worker] crawl requests not settled at stop (%s); the next"
                           " start settles them", redact_exception(e))
        try:
            db_connect.POOL.close_idle()
        except Exception as e:
            logger.warning("[crawl_worker] idle connections not closed (%s)", redact_exception(e))
        code = EXIT_FAILED if self.failure else EXIT_OK
        logger.info("[crawl_worker] crawl program stopped (exit %d)", code)
        return code


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    log_safety.install()
    load_dotenv()
    log_safety.refresh_secrets()
    db_connect.install()
    try:
        db_url = program_settings()
    except RefusedToStart as e:
        logger.error("[crawl_worker] not started: %s", e)
        return EXIT_CONFIG
    return asyncio.run(CrawlWorker(db_url, unit_file=installed_unit_file()).run())


if __name__ == "__main__":
    sys.exit(main())
