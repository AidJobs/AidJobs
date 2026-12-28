"""S-5: the website's side of running the crawl program as a process of its own.

- Role web: watch the scheduler lease. When the crawl program has not held a live lease for
  ALARM_AFTER_SECONDS, log an ERROR and mail the crawl-health recipient (the daily crawl-health
  mail is sent by the crawl program itself, so it cannot report its own absence). The same alarm
  is raised when the lease holder changes FLAP_CHANGES times within an hour (a crash loop).
- Role all: once this process holds the lease, clear what the split left behind: unconsumed
  catalogue signals, which are then applied as the website would have (pass and notices), and
  open crawl requests.
- Command line for the deploy scripts: `python -m app.crawler_watch lease|scheduler [env file]`
  prints one word and never a setting's value.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import time
from typing import Callable, Optional

import psycopg2
import psycopg2.errors

from app import db_connect
from app.log_safety import redact_exception

logger = logging.getLogger(__name__)

LEASE_NAME = "crawl_scheduler"  # orchestrator.SCHEDULER_LEASE_NAME
WATCH_EVERY_SECONDS = 60.0
# Longer than a deploy's pause and the lease's 240 s lifetime.
ALARM_AFTER_SECONDS = 600.0
ALARM_LOG_EVERY_SECONDS = 3600.0
ALARM_REPEAT_SECONDS = 6 * 3600.0
MAIL_RETRY_SECONDS = 900.0
FLAP_CHANGES = 3
FLAP_WINDOW_SECONDS = 3600.0
READ_FAILURES_ERROR = 10
CONNECT_TIMEOUT = 5
REQUEST_KEEP_DAYS = 30

PROBLEMS = {
    "none": "no process holds the crawl scheduler lease",
    "expired": "the crawl scheduler lease has lapsed",
    "all": "the crawl scheduler lease is held by a role all process",
    "no_table": "the scheduler_lease table is missing",
}

LEFTOVER_REQUEST = (
    "Cancelled: crawling moved back into the website process (role all); start it again if"
    " it is still wanted."
)

_TIMEOUTS_SQL = "SET LOCAL statement_timeout = '15s'; SET LOCAL lock_timeout = '5s'"
_LEASE_SQL = """
    SELECT holder_role, expires_at <= now(), holder_id FROM scheduler_lease WHERE name = %s
"""
_OWN_LEASE_SQL = """
    SELECT 1 FROM scheduler_lease
    WHERE name = %s AND holder_id = %s AND holder_role = 'all' AND expires_at > now()
    FOR UPDATE
"""
_SETTLE_SQL = """
    UPDATE crawl_requests r
    SET status = CASE WHEN l.status IN ('ok', 'warn') THEN 'done' ELSE 'failed' END,
        finished_at = now(),
        result = left(coalesce(l.status, 'unknown') || ': ' || coalesce(l.message, ''), 2000)
    FROM crawl_logs l
    WHERE r.status = 'running' AND r.run_id = l.id AND l.status IS DISTINCT FROM 'running'
"""
_CANCEL_SQL = """
    UPDATE crawl_requests
    SET status = 'cancelled', finished_at = now(), result = %s
    WHERE status IN ('queued', 'running')
"""
_PRUNE_REQUESTS_SQL = """
    DELETE FROM crawl_requests
    WHERE status IN ('done', 'failed', 'cancelled')
      AND finished_at < now() - make_interval(days => %s)
"""


def scheduler_disabled(environ=None) -> bool:
    value = (os.environ if environ is None else environ).get("AIDJOBS_DISABLE_SCHEDULER") or ""
    return value.lower() == "true"


def _connect():
    from app.db_config import db_config

    params = db_config.get_connection_params()
    if not params:
        raise RuntimeError("no database connection params for the crawler watch")
    return psycopg2.connect(**params, connect_timeout=CONNECT_TIMEOUT)


def lease_state(row) -> str:
    """none, expired, or the live holder's role (crawler or all)."""
    if row is None:
        return "none"
    role, expired = row
    return "expired" if expired else str(role)


def read_lease_holder() -> tuple:
    """(lease state, holder id or None)."""
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(_TIMEOUTS_SQL)
            cur.execute(_LEASE_SQL, (LEASE_NAME,))
            row = cur.fetchone()
            return ("none", None) if row is None else (lease_state(row[:2]), row[2])
    except psycopg2.errors.UndefinedTable:
        return "no_table", None
    finally:
        db_connect.end_open_transaction(conn)
        with contextlib.suppress(Exception):
            conn.close()


def read_lease() -> str:
    return read_lease_holder()[0]


def send_alarm_mail(subject: str, text: str) -> str:
    """sent, failed or log_only, through the daily crawl-health mail's settings."""
    from app import crawl_health

    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    to_addr = (os.getenv("AIDJOBS_HEALTH_TO") or "").strip()
    if not api_key or not to_addr:
        logger.warning("[crawler_watch] alarm not mailed (missing RESEND_API_KEY or"
                       " AIDJOBS_HEALTH_TO)")
        return "log_only"
    from_addr = (os.getenv("AIDJOBS_HEALTH_FROM") or "").strip() or crawl_health.DEFAULT_FROM
    try:
        status = crawl_health.send_resend(api_key=api_key, to_addr=to_addr,
                                          from_addr=from_addr, subject=subject, text=text)
    except Exception as e:
        logger.error("[crawler_watch] alarm mail failed: %s", redact_exception(e))
        return "failed"
    if 200 <= status < 300:
        logger.info("[crawler_watch] alarm mail sent; http_status=%s", status)
        return "sent"
    logger.error("[crawler_watch] alarm mail refused; http_status=%s", status)
    return "failed"


class CrawlerAlarm:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self.state = "unchecked"
        self.since: Optional[float] = None
        self.active = False
        self._logged: Optional[float] = None
        self._next_mail: Optional[float] = None
        self._holder: Optional[str] = None
        self._changes: list = []
        self._kind: Optional[str] = None

    def snapshot(self) -> dict:
        minutes = None if self.since is None else int((self._clock() - self.since) // 60)
        return {"active": self.active, "lease": self.state, "minutes": minutes,
                "holder_changes": len(self._changes)}

    def observe(self, state: str, holder: Optional[str] = None) -> None:
        now = self._clock()
        self.state = state
        if state == "unknown":
            return  # the database could not be asked; /api/db/status covers that
        if state == "crawler" and holder:
            if self._holder is not None and holder != self._holder:
                self._changes.append(now)
            self._holder = holder
        self._changes = [at for at in self._changes if now - at < FLAP_WINDOW_SECONDS]
        flapping = len(self._changes) >= FLAP_CHANGES
        if state in PROBLEMS:
            if self.since is None:
                self.since = now
        else:
            self.since = None
        lasted = 0.0 if self.since is None else now - self.since
        if state in PROBLEMS and lasted >= ALARM_AFTER_SECONDS:
            kind = "absent"
            what = f"{PROBLEMS[state]} for {int(lasted // 60)} minutes"
        elif flapping:
            kind = "flapping"
            what = (f"the crawl scheduler lease holder changed {len(self._changes)} times in"
                    " the last hour")
        else:
            if state not in PROBLEMS:
                if self.active:
                    logger.info("[crawler_watch] the crawl program holds the scheduler lease"
                                " again")
                    send_alarm_mail("AidJobs crawler is running again",
                                    "The crawl program holds the scheduler lease again.")
                self.active, self._logged, self._next_mail, self._kind = False, None, None, None
            return
        if self._kind == "flapping" and kind == "absent":
            self._next_mail = self._logged = None  # a crash loop became an outage: tell now
        self._kind = kind
        self.active = True
        if self._logged is None or now - self._logged >= ALARM_LOG_EVERY_SECONDS:
            self._logged = now
            logger.error("[crawler_watch] ALARM: %s; check systemctl status aidjobs-crawler",
                         what)
        if self._next_mail is None or now >= self._next_mail:
            delivery = send_alarm_mail(
                "AidJobs crawler alarm",
                f"Crawling may be off: {what}.\n\n"
                "On the server: systemctl status aidjobs-crawler and"
                " journalctl -u aidjobs-crawler -n 100.\n"
                "Runbook: docs/runbooks/crawler-cutover.md\n",
            )
            wait = MAIL_RETRY_SECONDS if delivery == "failed" else ALARM_REPEAT_SECONDS
            self._next_mail = now + wait


ALARM = CrawlerAlarm()


async def watch_loop(alarm: Optional[CrawlerAlarm] = None) -> None:
    alarm = alarm or ALARM
    failures = 0
    last_error = 0.0
    while True:
        # Wait first: the deploy starts the crawl program after this website is healthy.
        await asyncio.sleep(WATCH_EVERY_SECONDS)
        try:
            state, holder = await asyncio.to_thread(read_lease_holder)
            failures = 0
        except Exception as e:
            failures += 1
            state, holder = "unknown", None
            if failures == 1:
                logger.warning("[crawler_watch] could not read the scheduler lease: %s",
                               redact_exception(e))
            elif failures >= READ_FAILURES_ERROR and (
                failures == READ_FAILURES_ERROR
                or time.monotonic() - last_error >= ALARM_LOG_EVERY_SECONDS
            ):
                last_error = time.monotonic()
                logger.error("[crawler_watch] could not read the scheduler lease %d times in a"
                             " row, so the crawler is not watched: %s", failures,
                             redact_exception(e))
        try:
            await asyncio.to_thread(alarm.observe, state, holder)
        except Exception as e:
            logger.error("[crawler_watch] alarm check failed: %s", redact_exception(e))


def start_watch() -> Optional[asyncio.Task]:
    """Role web: watch the crawl program's lease unless the scheduler is switched off."""
    if scheduler_disabled():
        logger.info("[crawler_watch] not watching: AIDJOBS_DISABLE_SCHEDULER=true")
        return None
    logger.info("[crawler_watch] watching the crawl program's scheduler lease")
    return asyncio.create_task(watch_loop())


def clear_leftovers_once(orch) -> dict:
    """In one transaction, only while `orch` holds a live lease as role all."""
    from app import catalogue_rebuild

    holder = orch._lease_holder.holder_id
    conn = orch._get_db_conn(retries=1, timeout=CONNECT_TIMEOUT)
    try:
        with conn.cursor() as cur:
            cur.execute(_TIMEOUTS_SQL)
            cur.execute(_OWN_LEASE_SQL, (LEASE_NAME, holder))
            if cur.fetchone() is None:
                conn.rollback()
                return {}
            consumer = f"role-all:{holder}"[:400]
            claimed: list = []
            while True:
                batch = catalogue_rebuild.claim_catalogue_signals(cur, consumer)
                claimed.extend(batch)
                if len(batch) < catalogue_rebuild.SIGNAL_BATCH:
                    break
            signals_pruned = max(catalogue_rebuild.prune_catalogue_signals(cur), 0)
            cur.execute(_SETTLE_SQL)
            settled = max(cur.rowcount, 0)
            cur.execute(_CANCEL_SQL, (LEFTOVER_REQUEST,))
            cancelled = max(cur.rowcount, 0)
            cur.execute(_PRUNE_REQUESTS_SQL, (REQUEST_KEEP_DAYS,))
            requests_pruned = max(cur.rowcount, 0)
        conn.commit()
        return {"signals": len(claimed), "changed": sum(1 for s in claimed if s.changed),
                "claimed": claimed, "signals_pruned": signals_pruned,
                "settled": settled, "cancelled": cancelled, "requests_pruned": requests_pruned}
    except BaseException:
        with contextlib.suppress(Exception):
            conn.rollback()
        raise
    finally:
        conn.close()


async def clear_leftovers(orch) -> None:
    """Role all, after its scheduler started. Never raises."""
    if orch is None or db_connect.process_role() != db_connect.ROLE_ALL:
        return
    if not getattr(orch, "running", False):
        return
    try:
        await orch._wait_for_lease()
        if orch._lease_state != "held":
            return
        with db_connect.budget("crawler"):
            result = await asyncio.to_thread(clear_leftovers_once, orch)
    except Exception as e:
        logger.warning("[crawler_watch] leftovers of the crawl program not cleared: %s",
                       redact_exception(e))
        return
    if not any(result.values()):
        return
    logger.info(
        "[crawler_watch] role all cleared leftovers: %d signal(s) marked consumed, %d old"
        " signal(s) deleted, %d crawl request(s) settled, %d cancelled, %d old request(s)"
        " deleted",
        result.get("signals", 0), result.get("signals_pruned", 0), result.get("settled", 0),
        result.get("cancelled", 0), result.get("requests_pruned", 0),
    )
    claimed = result.get("claimed") or []
    if claimed:
        # Committed above, so each signal is served at most once, as in role web.
        from app import catalogue_rebuild

        try:
            catalogue_rebuild.apply_catalogue_signals(claimed)
        except Exception as e:
            logger.warning("[crawler_watch] leftover catalogue signals not applied: %s",
                           redact_exception(e))


def _cli(argv) -> int:
    if not argv or argv[0] not in ("lease", "scheduler"):
        print("usage: python -m app.crawler_watch lease|scheduler [env file]", file=sys.stderr)
        return 2
    from dotenv import dotenv_values, load_dotenv

    env_file = argv[1] if len(argv) > 1 else os.path.join(os.getcwd(), ".env")
    if argv[0] == "scheduler":
        print("disabled" if scheduler_disabled(dotenv_values(env_file)) else "enabled")
        return 0
    load_dotenv(env_file)
    try:
        state = read_lease()
    except Exception as e:
        print(f"lease unreadable: {type(e).__name__}", file=sys.stderr)
        print("unknown")
        return 1
    print(state)
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
