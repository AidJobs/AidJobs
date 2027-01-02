"""
Autonomous crawler orchestrator with scheduling by the rate of new jobs
"""
import asyncio
import contextlib
import functools
import logging
import os
import random
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional
from urllib.parse import parse_qs, urlparse

import psycopg2
import psycopg2.errors
from psycopg2.extras import RealDictCursor

from app import db_connect
from app.log_safety import REQUEST_ID, redact_exception, redact_text, stored_text
from contracts.d7 import (
    OPEN_OR_UNREAD_SUPPRESSED_SQL,
    SHELF_PROBE_BUDGET,
    SHELF_PROBE_LIMIT,
    d7_columns_ready,
    day_counts,
    expire_shelf_gone,
    extend_shelf_kept,
    is_successful_read,
    list_shelf_due,
    suppress_unread_sources,
    unsuppress_source,
)
from contracts.d7_probe import is_gone, is_still_there, probe_apply_url
from contracts.expiry import daily_pass, expire_absent
from contracts.job_check_lock import autopilot_waits, enrich_quiet, enrich_refused
from contracts.job_check_mode import (
    HOLD as JOB_CHECK_HOLD,
    LIVE as JOB_CHECK_LIVE,
    REPORT as JOB_CHECK_REPORT,
    configured_mode as job_check_configured_mode,
    effective_mode as job_check_effective_mode,
    schema_known_absent as job_check_schema_absent,
    rule_switched_on,
)
from contracts.job_check_restore import restore_seen
from contracts.lifecycle import run_lifecycle
from contracts.open_job import open_jobs_sql
from crawler_v2.api_crawler import SimpleAPICrawler
from crawler_v2.job_pages import (
    BLANK_DESC_ENRICH_RUN_KIND,
    SITES_WAF_ENRICH_QUIET_SECONDS,
    is_unicef_sites_careers_url,
)
from crawler_v2.rss_crawler import SimpleRSSCrawler
from crawler_v2.run_handle import RunHandle, crawl_budget
from crawler_v2.simple_crawler import SimpleCrawler

logger = logging.getLogger(__name__)

# Decision 13 targets (W-39): twice a day for UN and large NGOs, daily for the rest.
# Since C-8 these apply only until a source has CADENCE_MIN_HISTORY_DAYS of history.
# Keys are lower-case; look up with default_freq_days(). Unknown → 1 day.
DEFAULT_FREQ_DAYS = {
    'un': 0.5,
    'ingo': 0.5,
    'ngo': 1,
    'academic': 7,
    'private': 5,
}
# Stored crawl_frequency_days=3 is the pre-W-39 default; treat as automatic scheduling
# so live sources with a legacy 3 get the scheduler's own interval (D2, C-8).
_LEGACY_FREQ_DAYS = 3


def default_freq_days(org_type: Optional[str]) -> float:
    """Decision-13 base interval for an org type; unknown and blank → 1 day."""
    key = (org_type or "").strip().lower()
    if key in DEFAULT_FREQ_DAYS:
        return float(DEFAULT_FREQ_DAYS[key])
    return 1.0


def resolve_base_freq_days(crawl_frequency_days, org_type: Optional[str]) -> float:
    """Base interval before the C-8 cadence rules (D2).

    An explicit admin frequency is returned as given; compute_next_run caps it at 3 days
    while the source has jobs. Null, non-positive and the legacy column default 3 mean
    automatic scheduling and return the org-type default (0.5 cannot be stored as int).
    """
    if crawl_frequency_days is None or crawl_frequency_days <= 0:
        return default_freq_days(org_type)
    if crawl_frequency_days == _LEGACY_FREQ_DAYS:
        return default_freq_days(org_type)
    return float(crawl_frequency_days)


def is_custom_freq_days(crawl_frequency_days) -> bool:
    """True for an explicit admin frequency, as resolve_base_freq_days defines one."""
    return (
        crawl_frequency_days is not None
        and crawl_frequency_days > 0
        and crawl_frequency_days != _LEGACY_FREQ_DAYS
    )


# C-8: the interval is the time expected for one new job, measured over the last 14 days.
CADENCE_WINDOW_DAYS = 14
CADENCE_MIN_HISTORY_DAYS = 3
CADENCE_MIN_DAYS = 0.25
# Well inside D-7's 7-day unread rule, so a source's open jobs are not hidden between crawls.
# Also the cap on a custom frequency while the source has jobs.
CADENCE_MAX_DAYS_OPEN = 3.0
CADENCE_MAX_DAYS_EMPTY = 14.0


class CadenceInputs(NamedTuple):
    """What _CADENCE_SQL reads for one source."""

    history_days: Optional[float]  # since the first ok/warn listing crawl; None without one
    inserted: int  # new jobs in the window, after that first crawl
    has_open_jobs: bool  # an open job, or one hidden only by D-7 that would otherwise be open


_LISTING_READ_SQL = (
    "status IN ('ok', 'warn') AND (run_kind IS NULL OR run_kind <> %(enrich)s)"
)
_CADENCE_SQL = f"""
    WITH first_read AS (
        SELECT id, ran_at FROM crawl_logs
        WHERE source_id = %(source_id)s AND ran_at IS NOT NULL AND {_LISTING_READ_SQL}
        ORDER BY ran_at, id
        LIMIT 1
    )
    SELECT
        (SELECT EXTRACT(EPOCH FROM (NOW() - f.ran_at)) FROM first_read f),
        (SELECT COALESCE(SUM(inserted), 0) FROM crawl_logs
         WHERE source_id = %(source_id)s AND {_LISTING_READ_SQL}
           AND ran_at >= NOW() - make_interval(hours => %(window_hours)s)
           AND id <> (SELECT f.id FROM first_read f)),
        EXISTS (SELECT 1 FROM jobs j
                WHERE j.source_id = %(source_id)s AND {OPEN_OR_UNREAD_SUPPRESSED_SQL})
"""


def crawl_concurrency() -> int:
    """Crawl slots for this process. Default 1 on the Free-tier memory trial; clamp 1–3."""
    raw = os.getenv("AIDJOBS_CRAWL_CONCURRENCY", "").strip()
    if not raw:
        return 1
    try:
        value = int(raw)
    except ValueError:
        return 1
    return max(1, min(3, value))


CATALOGUE_CHANGE_KEYS = (
    "created_ids",
    "updated_ids",
    "returned_ids",
    "expired_ids",
    "unsuppressed_ids",
)


def crawl_changed_catalogue(result: dict) -> bool:
    """True when a finished crawl may have changed what the caches show (W-57).

    A crawl that only re-observed known jobs changes nothing but ``last_seen_at``,
    so its rebuild can wait up to an hour. When the result carries none of the id
    lists, the answer is unknown, and unknown counts as changed.
    """
    if not isinstance(result, dict):
        return True
    if not any(key in result for key in CATALOGUE_CHANGE_KEYS):
        return True
    return any(result.get(key) for key in CATALOGUE_CHANGE_KEYS)


def daily_pass_changed_catalogue(outcome: dict) -> bool:
    """True when a daily pass changed catalogue-visible state (T2-03).

    ``expired_ids`` already includes deadline expiry, unread suppress, and shelf
    expiry. Description drops also need a title-facts / landings refresh.
    ``updated_ids`` are jobs the per-job check restored.
    """
    if not isinstance(outcome, dict):
        return False
    if outcome.get("expired_ids") or outcome.get("updated_ids"):
        return True
    return int(outcome.get("descriptions_dropped") or 0) > 0


GLOBAL_MAX_CONCURRENCY = crawl_concurrency()
SCHEDULER_INTERVAL_SECONDS = 300  # 5 minutes: the longest wait between rounds
MAX_SOURCES_PER_RUN = 20
# C-6: a wait for a due source ends this long after its time, and is never shorter.
SCHEDULER_MIN_SLEEP_SECONDS = 1
# C-6: the enrich autopilot runs in the scheduler loop at most this often.
PERIODIC_TASKS_INTERVAL_SECONDS = 300
# C-7: the daily task (daily pass, paused retry, crawl-health mail).
DAILY_TASK_OFFSET_SECONDS = 60  # after 00:00 UTC, so the database's CURRENT_DATE has moved on
DAILY_BATCH_PAUSE_SECONDS = 5
DAILY_ERROR_BACKOFF_SECONDS = 30
DAILY_ERROR_BACKOFF_MAX_SECONDS = 900
DAILY_ROLLOVER_RETRY_SECONDS = 30
# The mail goes out this long after the day's pass started even when the pass is unfinished.
DAILY_MAIL_DEADLINE_SECONDS = 3600
# ... and no later than this before 00:00 UTC, so a day begun late still gets its mail.
DAILY_MAIL_BEFORE_MIDNIGHT_SECONDS = 300
_SHELF_MAIL_KEYS = ("shelf_expired", "shelf_extended", "shelf_inconclusive")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _daily_backoff(failures: int, base: float = DAILY_ERROR_BACKOFF_SECONDS) -> float:
    return min(base * 2 ** min(max(failures - 1, 0), 16), DAILY_ERROR_BACKOFF_MAX_SECONDS)


def _daily_made_progress(outcome: Dict) -> bool:
    return any(outcome.get(key) for key in (
        "expired", "descriptions_dropped", "unread_suppressed", "job_check_progress",
        *_SHELF_MAIL_KEYS))
# After a refusal or a challenge, the next scheduled crawl waits at least this long (W-34).
REFUSAL_WAIT = timedelta(hours=24)
# T2-06: empty listing streak that counts as one source failure (per third empty).
EMPTY_FAILURE_STREAK = 3
# T2-06: weekly probe of paused sources (cap per UTC day, soft in-process).
PAUSED_RETRY_MIN_AGE = timedelta(days=7)
MAX_PAUSED_RETRIES_PER_DAY = 5
WEEKLY_PAUSED_RETRY_MESSAGE = "weekly paused retry"
# One below _update_source's auto-pause at 5 failures, so one more source failure pauses again.
PAUSED_RETRY_FAILURES = 4

RECOVERY_INTERVAL_SECONDS = 300
ORPHAN_RUN_AGE = timedelta(minutes=2)
# A manual run that gets a slot with less than this left of its limit does not start.
MANUAL_MIN_REMAINING = timedelta(minutes=5)
SHUTDOWN_DEADLINE_SECONDS = 20
# Finishing plus one recovery interval: the lock must outlive the limit by more than this.
_LIFETIME_MARGIN = timedelta(minutes=6)

EXPIRED_MESSAGE = "Lock expired, cause unknown"
ORPHAN_MESSAGE = "Interrupted: run had no lock"
SHUTDOWN_MESSAGE = "Interrupted: the server shut down"
NO_SLOT_MESSAGE = "Interrupted: no free crawl slot"

# Set at the start of every run step, so a stuck database cannot hold run, lock, or source rows
# indefinitely.
_STEP_TIMEOUTS_SQL = (
    "SET LOCAL statement_timeout = '30s'; "
    "SET LOCAL idle_in_transaction_session_timeout = '60s'"
)


def blank_desc_enrich_autopilot_enabled() -> bool:
    """Server env BLANK_DESC_ENRICH_AUTOPILOT; off unless explicitly enabled."""
    return os.getenv("BLANK_DESC_ENRICH_AUTOPILOT", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


# Consecutive finished enrich runs with zero updates while blanks remain → pause autopilot.
ENRICH_AUTOPILOT_ZERO_STREAK = 3


def _minutes_setting(name: str, default: int) -> timedelta:
    raw = os.getenv(name, "").strip()
    return timedelta(minutes=float(raw) if raw else default)


def crawl_time_settings() -> tuple:
    """(time limit, lock lifetime) from the environment; refuses a lifetime that is too short."""
    limit = _minutes_setting("CRAWL_TIME_LIMIT_MINUTES", 15)
    lifetime = _minutes_setting("CRAWL_LOCK_TTL_MINUTES", 25)
    if limit <= timedelta(0) or lifetime <= limit + _LIFETIME_MARGIN:
        raise ValueError(
            "CRAWL_LOCK_TTL_MINUTES must be longer than CRAWL_TIME_LIMIT_MINUTES plus 6 minutes"
        )
    return limit, lifetime


def _row_id(row):
    """First column, or the id field when the cursor returns a mapping."""
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get("id")
    return row[0]


@functools.lru_cache(maxsize=8)
def _url_shape(db_url: str):
    """(host name, port, sslmode in the URL, use as written) for _get_db_conn, read once per URL.

    "As written" means no IPv4 lookup: no host, or a host already written as an address.
    urlparse strips IPv6 brackets, so an IPv6 literal is still looked up (and finds no IPv4).
    The port is None when urllib cannot read it; the URL is then tried only as written.
    """
    parsed = urlparse(db_url)
    hostname = parsed.hostname
    url_sslmode = (parse_qs(parsed.query).get("sslmode") or [""])[0].strip().lower()
    as_written = (
        not hostname
        or hostname.startswith('[')
        or (hostname.replace('.', '').replace(':', '').isdigit() and ':' not in hostname)
    )
    try:
        port = parsed.port or 5432
    except ValueError:
        port = None
    return hostname, port, url_sslmode, as_written


def _ipv6_unreachable(error: BaseException) -> bool:
    text = str(error)
    return "Network is unreachable" in text or "2406:" in text or "::" in text


def overdue_hours(next_run_at, *, now=None):
    """Hours since a TIMESTAMPTZ next_run_at. The database value is timezone-aware."""
    if now is None:
        now = datetime.now(timezone.utc)
    return (now - next_run_at).total_seconds() / 3600


# C-6: which sources the scheduler crawls and in what order, shared by the due selection and
# the wait after a round.
_ACTIVE_SOURCE_SQL = "status = 'active'"
_DUE_ORDER_SQL = (
    f"{_ACTIVE_SOURCE_SQL} AND (next_run_at IS NULL OR next_run_at <= NOW())"
    " ORDER BY next_run_at NULLS FIRST, id"
)

# C-6: what the scheduler waits for after a round. The interval is the database's, so a skew
# between this process's clock and the database's does not move it.
_NEXT_DUE_SQL = f"""
    SELECT
        EXISTS (
            SELECT 1 FROM (
                SELECT id FROM sources
                WHERE {_DUE_ORDER_SQL}
                LIMIT %(limit)s
            ) next_round
            WHERE next_round.id <> ALL(%(attempted)s::uuid[])
        ),
        (
            SELECT EXTRACT(EPOCH FROM (MIN(next_run_at) - NOW()))
            FROM sources
            WHERE {_ACTIVE_SOURCE_SQL}
              AND next_run_at > NOW()
              AND id <> ALL(%(attempted)s::uuid[])
        )
"""


# S-2: one scheduler per database. The holder renews its scheduler_lease row every
# LEASE_RENEW_SECONDS; the row lapses LEASE_TTL_SECONDS after the last renewal, on the database's
# clock, and any process may then take it. While the table does not exist (its migration is
# held) the scheduler runs without a lease, exactly as before.
SCHEDULER_LEASE_NAME = "crawl_scheduler"
LEASE_RENEW_SECONDS = 60
LEASE_TTL_SECONDS = 240
LEASE_RETRY_MAX_SECONDS = 300
# A claim with no answer by then counts as failed; its thread is waited for, never doubled.
LEASE_CLAIM_TIMEOUT_SECONDS = LEASE_RENEW_SECONDS / 2
LEASE_CONNECT_TIMEOUT = 5
LEASE_RELEASE_TIMEOUT_SECONDS = 10
# The holder_role of role all; the crawl program holds the lease as "crawler" (S-3). The website
# alone (role web) never starts the scheduler, so it never holds the lease.
LEASE_ROLE = "all"

LEASE_HELD = "held"
LEASE_OTHER = "other"
LEASE_NO_TABLE = "no_table"
LEASE_ERROR = "error"

_BOOT_ID_FILE = Path("/proc/sys/kernel/random/boot_id")

_LEASE_TIMEOUTS_SQL = "SET LOCAL statement_timeout = '5s'; SET LOCAL lock_timeout = '5s'"
_LEASE_TABLE_SQL = "SELECT to_regclass('public.scheduler_lease') IS NOT NULL"
_LEASE_READ_SQL = """
    SELECT holder_id, holder_host, holder_pid, holder_boot_id, holder_role, expires_at,
           expires_at <= now() AS expired
    FROM scheduler_lease
    WHERE name = %(name)s
"""
# Takes a free or lapsed lease, or renews this holder's own; a live lease of another holder is
# left alone (no row returned). acquired_at changes only when the holder changes.
_LEASE_CLAIM_SQL = """
    INSERT INTO scheduler_lease AS lease (
        name, holder_id, holder_host, holder_pid, holder_boot_id, holder_role,
        acquired_at, renewed_at, expires_at
    ) VALUES (
        %(name)s, %(holder_id)s, %(host)s, %(pid)s, %(boot_id)s, %(role)s,
        now(), now(), now() + %(ttl)s * interval '1 second'
    )
    ON CONFLICT (name) DO UPDATE SET
        holder_id = EXCLUDED.holder_id,
        holder_host = EXCLUDED.holder_host,
        holder_pid = EXCLUDED.holder_pid,
        holder_boot_id = EXCLUDED.holder_boot_id,
        holder_role = EXCLUDED.holder_role,
        acquired_at = CASE WHEN lease.holder_id = EXCLUDED.holder_id
                           THEN lease.acquired_at ELSE now() END,
        renewed_at = now(),
        expires_at = EXCLUDED.expires_at
    WHERE lease.holder_id = EXCLUDED.holder_id OR lease.expires_at <= now()
    RETURNING expires_at
"""
# Only for a holder of this host and boot whose process is gone; the holder id must still match.
_LEASE_TAKE_DEAD_SQL = """
    UPDATE scheduler_lease SET
        holder_id = %(holder_id)s,
        holder_host = %(host)s,
        holder_pid = %(pid)s,
        holder_boot_id = %(boot_id)s,
        holder_role = %(role)s,
        acquired_at = now(),
        renewed_at = now(),
        expires_at = now() + %(ttl)s * interval '1 second'
    WHERE name = %(name)s AND holder_id = %(dead_holder_id)s
    RETURNING expires_at
"""
_LEASE_RELEASE_SQL = """
    DELETE FROM scheduler_lease WHERE name = %(name)s AND holder_id = %(holder_id)s
"""


class LeaseHolder(NamedTuple):
    holder_id: str
    host: str
    pid: int
    boot_id: str
    role: str


def _boot_id() -> str:
    """Linux's id for this boot of the host; blank elsewhere. Pids are only unique within it."""
    try:
        return _BOOT_ID_FILE.read_text(encoding="ascii").strip()[:64]
    except (OSError, UnicodeDecodeError):
        return ""


def lease_holder(role: str = LEASE_ROLE) -> LeaseHolder:
    host = (socket.gethostname() or "unknown")[:255]
    pid = os.getpid()
    boot_id = _boot_id()
    return LeaseHolder(f"{host}:{pid}:{boot_id or '-'}", host, pid, boot_id, role)


def _pid_alive(pid: int) -> bool:
    """False only when this host can tell the process is gone. On Windows os.kill would end
    the process instead of probing it, so the answer there is always "may be alive"."""
    if os.name != "posix":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _lease_row(row) -> Optional[Dict]:
    if row is None:
        return None
    keys = ("holder_id", "holder_host", "holder_pid", "holder_boot_id", "holder_role",
            "expires_at", "expired")
    return dict(zip(keys, row))


def _holder_gone(row: Optional[Dict], holder: LeaseHolder, pid_alive) -> bool:
    """A holder of this host and boot whose process no longer runs (killed, crashed)."""
    return bool(
        row
        and holder.boot_id
        and row["holder_host"] == holder.host
        and row["holder_boot_id"] == holder.boot_id
        and row["holder_pid"] != holder.pid
        and not pid_alive(row["holder_pid"])
    )


def claim_scheduler_lease(
    cur,
    holder: LeaseHolder,
    *,
    check_table: bool = False,
    held: bool = False,
    name: str = SCHEDULER_LEASE_NAME,
    ttl_seconds: int = LEASE_TTL_SECONDS,
    pid_alive=None,
) -> Dict:
    """Take or renew the lease in the caller's transaction; the caller commits.

    {"state": LEASE_NO_TABLE} when check_table finds no table; {"state": LEASE_HELD,
    "expires_at", "prior"} when this holder has it; {"state": LEASE_OTHER, "holder"} when another
    holder's lease is live. held=True (a renewal) runs the claim alone: one statement.
    """
    if check_table:
        cur.execute(_LEASE_TABLE_SQL)
        if not cur.fetchone()[0]:
            return {"state": LEASE_NO_TABLE}
    params = {
        "name": name,
        "holder_id": holder.holder_id,
        "host": holder.host,
        "pid": holder.pid,
        "boot_id": holder.boot_id,
        "role": holder.role,
        "ttl": int(ttl_seconds),
    }
    prior = None
    if not held:
        cur.execute(_LEASE_READ_SQL, params)
        prior = _lease_row(cur.fetchone())
    cur.execute(_LEASE_CLAIM_SQL, params)
    row = cur.fetchone()
    if row is not None:
        return {"state": LEASE_HELD, "expires_at": row[0], "prior": prior}
    cur.execute(_LEASE_READ_SQL, params)
    current = _lease_row(cur.fetchone())
    if _holder_gone(current, holder, pid_alive or _pid_alive):
        cur.execute(_LEASE_TAKE_DEAD_SQL, {**params, "dead_holder_id": current["holder_id"]})
        row = cur.fetchone()
        if row is not None:
            return {"state": LEASE_HELD, "expires_at": row[0], "prior": current,
                    "took_over_dead": True}
    return {"state": LEASE_OTHER, "holder": current}


def release_scheduler_lease(cur, holder: LeaseHolder, *, name: str = SCHEDULER_LEASE_NAME) -> bool:
    """Delete this holder's row, never another's; the caller commits."""
    cur.execute(_LEASE_RELEASE_SQL, {"name": name, "holder_id": holder.holder_id})
    return cur.rowcount == 1


# S-3: AIDJOBS_PROCESS_ROLE (app.db_connect.process_role). Role all runs the scheduler and, after
# each crawl, the website's steps itself, as before. Role crawler runs the scheduler and hands
# each change to the website as one catalogue_signals row. Role web never runs the scheduler.
SIGNAL_TABLE_SQL = "SELECT to_regclass('public.catalogue_signals') IS NOT NULL"


def runs_scheduler(role: str) -> bool:
    return role != db_connect.ROLE_WEB


def _lease_role(role: str) -> str:
    return db_connect.ROLE_CRAWLER if role == db_connect.ROLE_CRAWLER else LEASE_ROLE


class CrawlerOrchestrator:
    """Manages autonomous crawling, scheduled by each source's rate of new jobs"""
    
    def __init__(self, db_url: str):
        self.db_url = db_url
        self.html_crawler = SimpleCrawler(db_url)
        self.rss_crawler = SimpleRSSCrawler(db_url)
        self.api_crawler = SimpleAPICrawler(db_url)
        self.running = False
        self.semaphore = asyncio.Semaphore(GLOBAL_MAX_CONCURRENCY)
        self.time_limit, self.lock_lifetime = crawl_time_settings()
        self._queued: set = set()
        # C-6: (ids the last waited round selected, crawls it started); None until one ends.
        self._last_round: Optional[tuple] = None
        self._tasks: set = set()
        self._closing: set = set()
        self._scheduler_task: Optional[asyncio.Task] = None
        self._recovery_task: Optional[asyncio.Task] = None
        # Autopilot pause warn once per source until a non-zero enrich clears the streak.
        self._enrich_autopilot_pause_logged: set = set()
        # The database's day of the last complete daily pass in this process.
        self._daily_pass_day = None
        # C-7: every id probed this database day in this process; none is probed twice a day.
        self._shelf_skip_day = None
        self._shelf_skip_ids: set = set()
        # C-7: the day's D-7 counts for the mail; the shelf counts add up over its batches.
        self._last_d7_mail: dict = {}
        self._d7_mail_day = None
        # C-7: the daily task. _daily_db_day is the CURRENT_DATE the last prepare read;
        # while _daily_after_day is set, a database day not past it is left alone.
        self._daily_task: Optional[asyncio.Task] = None
        self._daily_stop = threading.Event()
        self._daily_db_day = None
        self._daily_after_day = None
        self._daily_only_day = None
        self._daily_probe_until: Optional[float] = None
        # True while a batch runs after the mail went out or its deadline passed.
        self._daily_mail_gone = False
        self._daily_mail_day = None
        self._daily_state: Optional[Dict] = None
        self._daily_batch_task: Optional[asyncio.Future] = None
        self._paused_retry_failed = False
        # T2-06: soft per-process daily cap for weekly paused-source probes.
        self._paused_retry_day = None
        self._paused_retry_count = 0
        self._last_paused_retry: dict = {}
        # S-2: the scheduler lease, kept by lease_loop; scheduler rounds wait on _lease_ok.
        # process_role() raises on an unknown AIDJOBS_PROCESS_ROLE: no orchestrator is built.
        self._lease_holder = lease_holder(_lease_role(db_connect.process_role()))
        self._signal_no_table_logged = False
        self._lease_task: Optional[asyncio.Task] = None
        self._lease_ok: Optional[asyncio.Event] = None
        self._lease_state: Optional[str] = None
        self._lease_acquired = False
        # The claim running in its thread, until its answer is noted; started at monotonic time.
        self._lease_inflight: Optional[asyncio.Task] = None
        self._lease_inflight_started = 0.0
        # Monotonic deadline from the last successful claim: the lease is the database's until
        # then at least. Rounds start only while more than one renewal of it is left.
        self._lease_valid_until: Optional[float] = None
        self._lease_paused_since: Optional[float] = None
        self._lease_failures = 0
        self._lease_other_logged: Optional[str] = None
        # A release waits for a claim still running in its thread, so it cannot be undone by it.
        self._lease_db_lock = threading.Lock()
    
    def _get_db_conn(self, retries=3, timeout=10):
        """Get database connection with retry logic and IPv4 preference"""
        import socket

        hostname, port, url_sslmode, as_written = _url_shape(self.db_url)

        # PGSSLMODE=verify-full checks the certificate against the host name, so an address-only
        # URL would fail; libpq is given the name and finds an IPv4 or IPv6 address itself.
        verify_full = (url_sslmode or os.getenv("PGSSLMODE", "").strip().lower()) == "verify-full"

        # The URL is never rebuilt: its password stays exactly as written (a rebuilt URL encoded
        # an already-encoded "%" again, so every IPv4 attempt failed its login). The IPv4 address
        # goes to libpq as hostaddr; the host name stays for TLS and the password file.
        attempts = []
        if not (verify_full or as_written):
            try:
                if port is None:
                    raise ValueError("the port in the URL cannot be read")
                addr_info = socket.getaddrinfo(hostname, port, socket.AF_INET, socket.SOCK_STREAM)
                if addr_info:
                    ipv4_addr = addr_info[0][4][0]
                    attempts.append({'hostaddr': ipv4_addr})
                    logger.debug(f"[orchestrator] Resolved {hostname} to IPv4: {ipv4_addr}")
            except (socket.gaierror, ValueError, OSError) as e:
                logger.warning(f"[orchestrator] Could not resolve {hostname} to IPv4: {redact_exception(e)}")
        # Always try the URL alone, as the fallback or as the only attempt.
        attempts.append({})

        # Try each way with retries. The last exception is kept to be raised, never stored or
        # shown as text.
        failure = None
        for extra in attempts:
            for attempt in range(retries):
                try:
                    conn_params = {
                        'dsn': self.db_url,
                        **extra,
                        'connect_timeout': timeout,
                    }
                    conn = psycopg2.connect(**conn_params)
                    logger.debug(f"[orchestrator] Successfully connected to database (attempt {attempt + 1})")
                    return conn
                except psycopg2.OperationalError as e:
                    failure = e
                    
                    # Check if it's an IPv6/unreachable error
                    if _ipv6_unreachable(e):
                        if extra is attempts[-1] and attempt == retries - 1:
                            # Last way and last attempt - this is the final failure
                            logger.error(f"[orchestrator] Database connection failed (IPv6 unreachable). Tried {len(attempts)} way(s) with {retries} attempt(s) each.")
                            logger.error(f"[orchestrator] Error: {redact_exception(e)}")
                            logger.error(f"[orchestrator] Suggestion: Check that AIDJOBS_DB_URL points at the database (the local connection pool) and that the pool and database are up.")
                        elif attempt < retries - 1:
                            wait_time = (attempt + 1) * 2
                            logger.warning(f"[orchestrator] Connection attempt {attempt + 1}/{retries} failed (IPv6 issue): {redact_exception(e)}. Retrying in {wait_time}s...")
                            time.sleep(wait_time)
                        continue
                    else:
                        # Different error, log and continue
                        if attempt < retries - 1:
                            wait_time = (attempt + 1) * 2
                            logger.warning(f"[orchestrator] Connection attempt {attempt + 1}/{retries} failed: {redact_exception(e)}. Retrying in {wait_time}s...")
                            time.sleep(wait_time)
                        else:
                            logger.error(f"[orchestrator] Database connection failed after {retries} attempts: {redact_exception(e)}")
                except Exception as e:
                    failure = e
                    logger.error(f"[orchestrator] Unexpected database connection error: {redact_exception(e)}")
                    break
            
            # If we successfully connected, break out of URL loop
            if failure and "Network is unreachable" not in str(failure):
                continue
        
        # If we get here, all connection attempts failed
        if failure:
            raise failure
        else:
            raise Exception("Database connection failed: Unknown error")
    
    def compute_next_run(
        self,
        base_freq_days,
        org_type: Optional[str],
        consecutive_failures: int,
        cadence: Optional[CadenceInputs] = None,
    ) -> datetime:
        """Next run from the source's rate of new jobs (C-8).

        A custom frequency stays the interval, capped at 3 days after backoff and jitter
        while the source has jobs or when the cadence inputs are unknown. Otherwise the
        interval is the time expected for one new job, or the org-type default under 3 days
        of history, clamped to 6 hours up to 3 days with jobs or 14 days without. Without
        cadence inputs the org-type default is used with the 3-day maximum. Then failure
        backoff, jitter and the clamp again. Jobs hidden only by D-7 count as jobs.
        REFUSAL_WAIT is applied by the caller after this returns.
        """
        custom = is_custom_freq_days(base_freq_days)
        freq_days = resolve_base_freq_days(base_freq_days, org_type)
        ceiling = CADENCE_MAX_DAYS_OPEN
        if not custom:
            if cadence is not None:
                if not cadence.has_open_jobs:
                    ceiling = CADENCE_MAX_DAYS_EMPTY
                history = cadence.history_days
                if history is not None and history >= CADENCE_MIN_HISTORY_DAYS:
                    window = min(float(CADENCE_WINDOW_DAYS), history)
                    freq_days = window / cadence.inserted if cadence.inserted > 0 else ceiling
            freq_days = min(ceiling, max(CADENCE_MIN_DAYS, freq_days))

        if consecutive_failures > 0:
            backoff_hours = 6 * (2 ** min(consecutive_failures, 4))
            backoff_days = min(7, backoff_hours / 24.0)
            freq_days = max(freq_days, backoff_days)
            logger.debug(
                "[orchestrator] %s failures -> backoff=%s days",
                consecutive_failures,
                backoff_days,
            )

        jitter_factor = random.uniform(0.85, 1.15)
        freq_days *= jitter_factor
        if not custom:
            freq_days = min(ceiling, max(CADENCE_MIN_DAYS, freq_days))
        elif cadence is None or cadence.has_open_jobs:
            freq_days = min(CADENCE_MAX_DAYS_OPEN, freq_days)
        return datetime.utcnow() + timedelta(days=freq_days)

    def _cadence_inputs(self, cur, source_id) -> Optional[CadenceInputs]:
        """The source's cadence inputs inside the caller's tx; None when they cannot be read."""
        cur.execute("SAVEPOINT run_cadence")
        try:
            cur.execute(_CADENCE_SQL, {
                "source_id": source_id,
                "enrich": BLANK_DESC_ENRICH_RUN_KIND,
                "window_hours": CADENCE_WINDOW_DAYS * 24,
            })
            seconds, inserted, has_open_jobs = cur.fetchone()
            inputs = CadenceInputs(
                None if seconds is None else float(seconds) / 86400,
                int(inserted or 0),
                bool(has_open_jobs),
            )
            cur.execute("RELEASE SAVEPOINT run_cadence")
            return inputs
        except Exception as exc:
            cur.execute("ROLLBACK TO SAVEPOINT run_cadence")
            logger.warning(
                "[orchestrator] Could not read the cadence inputs for source %s: %s",
                source_id, redact_exception(exc),
            )
            return None

    async def get_due_sources(self, limit: int = MAX_SOURCES_PER_RUN) -> List[Dict]:
        """Due sources, oldest first; read off the event loop."""
        return await asyncio.to_thread(self._due_sources, limit)

    def _due_sources(self, limit: int) -> List[Dict]:
        """Active sources that are due (C-6): never scheduled first, then the longest due,
        then by id. One query."""
        conn = self._get_db_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(f"""
                    SELECT id, org_name, careers_url, source_type, org_type,
                           parser_hint, crawl_frequency_days, consecutive_failures,
                           consecutive_nochange, last_crawled_at, next_run_at,
                           status, last_crawl_status
                    FROM sources
                    WHERE {_DUE_ORDER_SQL}
                    LIMIT %s
                """, (limit,))
                return [dict(source) for source in cur.fetchall()]
        finally:
            conn.close()

    def _next_due(self, attempted) -> tuple:
        """(backlog, seconds until the next future due time or None), on the database's clock.

        backlog: the next round would select a due source this round did not attempt.
        Attempted sources are left out of both, so one still due cannot shorten the wait.
        """
        conn = self._get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                cur.execute(_NEXT_DUE_SQL, {
                    "attempted": sorted(str(source_id) for source_id in attempted),
                    "limit": MAX_SOURCES_PER_RUN,
                })
                backlog, next_in = cur.fetchone()
            conn.rollback()
        finally:
            conn.close()
        return bool(backlog), None if next_in is None else float(next_in)

    # ------------------------------------------------------------------
    # Crawl runs. Rows are always locked in one order: run rows (crawl_logs), then the lock
    # row (crawl_locks), then the source row, then job rows. Acquire is the one exception:
    # its new run row cannot be contended, because no other transaction knows it exists.
    # A job save first holds the source row FOR KEY SHARE (W-52), which conflicts only with a
    # source delete's FOR UPDATE, never with the FOR NO KEY UPDATE taken here, so that earlier
    # lock adds no deadlock (contracts/run_ownership.py).
    # Ownership of a run is checked on its crawl_logs row, never assumed from the lock.
    # ------------------------------------------------------------------

    async def crawl_source(self, source: Dict, run: Optional[RunHandle] = None) -> Dict:
        """
        Crawl a single source as the given run.

        Returns:
            {'status': 'ok'|'warn'|'fail'|'failed', 'message': str, 'counts': dict,
             'duration_ms': int}
        """
        start_time = time.time()
        url = source['careers_url']
        source_type = source['source_type']

        logger.info(f"[orchestrator] Starting crawl: {source['org_name']} ({url})")

        # Every request of the crawl spends this budget; a refusal recorded in it stops the rest.
        with crawl_budget() as budget:
            try:
                if source_type == 'rss':
                    result = await self.rss_crawler.crawl_source(source, run)
                elif source_type in ['api', 'json']:
                    result = await self.api_crawler.crawl_source(source, run)
                else:  # html (default)
                    result = await self.html_crawler.crawl_source(source, run)
                result['duration_ms'] = int((time.time() - start_time) * 1000)
            except Exception as e:
                logger.error(f"[orchestrator] Error crawling {url}: {redact_exception(e)}")
                from app.failure_class import FAILURE_INFRA, classify_failure_class

                fail_message = stored_text(e, 500)
                result = {
                    'status': 'fail',
                    'message': fail_message,
                    'counts': {'found': 0, 'inserted': 0, 'updated': 0, 'skipped': 0},
                    'duration_ms': int((time.time() - start_time) * 1000),
                    # Unexpected crawl exceptions default to infra (T2-06).
                    'failure_class': classify_failure_class(
                        status='fail',
                        message=fail_message,
                        refused=False,
                        explicit=FAILURE_INFRA,
                    ),
                }
            if budget.refused:
                result['refused'] = True
                from app.failure_class import FAILURE_REFUSAL

                result['failure_class'] = FAILURE_REFUSAL
                logger.warning(
                    "[orchestrator] %s refused the crawl (%s); next run not before 24 hours",
                    source['org_name'], budget.refused,
                )
            return result

    def _lifetime_sql(self) -> str:
        return f"{int(self.lock_lifetime.total_seconds())} seconds"

    def _acquire(self, source_id: str, scheduled: bool):
        """Take the lock and open a running row. (run_id, True), or (None, False, reason)."""
        conn = self._get_db_conn()
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    cur.execute(
                        """
                        INSERT INTO crawl_locks (source_id, locked_at)
                        VALUES (%s, NOW())
                        ON CONFLICT (source_id) DO NOTHING
                        RETURNING source_id
                        """,
                        (source_id,),
                    )
                    if cur.fetchone() is None:
                        conn.rollback()
                        return None, False, "locked"
                    if not scheduled:
                        # A pending source is not crawled by hand either (W-40): it may have been
                        # added as pending after the admin's check of its status.
                        cur.execute("SELECT status FROM sources WHERE id = %s", (source_id,))
                        status_row = cur.fetchone()
                        if status_row and status_row[0] == "pending_validation":
                            conn.rollback()
                            return None, False, "not due"
                    if scheduled:
                        cur.execute(
                            """
                            SELECT status = 'active'
                                   AND (next_run_at IS NULL OR next_run_at <= NOW())
                            FROM sources WHERE id = %s
                            """,
                            (source_id,),
                        )
                        row = cur.fetchone()
                        if not row or not row[0]:
                            conn.rollback()
                            return None, False, "not due"
                    # The source's open jobs that are not hidden as the run starts: what the
                    # crawl's matches are measured against (contract §6). A passed deadline
                    # makes a job expired under that policy, whatever its stored status says.
                    cur.execute(
                        f"""
                        INSERT INTO crawl_logs (
                            source_id, ran_at, found, inserted, updated,
                            skipped, status, message, active_at_start
                        ) VALUES (
                            %s, NOW(), 0, 0, 0, 0, 'running', 'queued',
                            (SELECT COUNT(*) FROM jobs
                             WHERE source_id = %s AND {open_jobs_sql()})
                        )
                        RETURNING id
                        """,
                        (source_id, source_id),
                    )
                    run_id = _row_id(cur.fetchone())
                conn.commit()
                return run_id, True, None
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    def _read_lock(self, source_id: str):
        """(lock time, expired, owning running run id), locking nothing; None if unlocked."""
        conn = self._get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                cur.execute(
                    """
                    SELECT l.locked_at, l.locked_at < NOW() - %s::interval,
                           (SELECT r.id FROM crawl_logs r
                            WHERE r.source_id = l.source_id AND r.status = 'running'
                              AND r.ran_at = l.locked_at
                            LIMIT 1)
                    FROM crawl_locks l WHERE l.source_id = %s
                    """,
                    (self._lifetime_sql(), source_id),
                )
                row = cur.fetchone()
            conn.rollback()
            if row is None:
                return None
            return row[0], bool(row[1]), row[2]
        finally:
            conn.close()

    def _take_over(self, source_id: str, health: Optional[Dict] = None) -> bool:
        """End an expired lock: owner run fail (counted once), orphans interrupted, lock deleted.

        False when the lock is no longer expired, is gone, or its rows are busy (skip, try later).
        health is unused since C-8 and kept for callers that still pass it.
        """
        conn = self._get_db_conn()
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    cur.execute("SET LOCAL lock_timeout = '5s'")
                    cur.execute(
                        """
                        SELECT id, ran_at, run_kind FROM crawl_logs
                        WHERE source_id = %s AND status = 'running'
                        ORDER BY id FOR UPDATE
                        """,
                        (source_id,),
                    )
                    running = cur.fetchall()
                    cur.execute(
                        """
                        SELECT locked_at FROM crawl_locks
                        WHERE source_id = %s AND locked_at < NOW() - %s::interval
                        FOR UPDATE
                        """,
                        (source_id, self._lifetime_sql()),
                    )
                    lock = cur.fetchone()
                    if lock is None:
                        conn.rollback()
                        return False
                    locked_at = lock[0]
                    owners = [row for row in running if row[1] == locked_at]
                    orphans = [row[0] for row in running if row[1] != locked_at]
                    if owners:
                        owner_kind = owners[0][2]
                        expired_message = EXPIRED_MESSAGE
                        if owner_kind == BLANK_DESC_ENRICH_RUN_KIND:
                            # Takeover assumes WAF hang; stamp refused: for autopilot 24h wait.
                            expired_message = f"refused: {EXPIRED_MESSAGE}"
                        cur.execute(
                            "UPDATE crawl_logs SET status = 'fail', message = %s WHERE id = %s",
                            (expired_message, owners[0][0]),
                        )
                    for orphan in orphans:
                        cur.execute(
                            "UPDATE crawl_logs SET status = 'interrupted', message = %s"
                            " WHERE id = %s",
                            (ORPHAN_MESSAGE, orphan),
                        )
                    cur.execute(
                        "DELETE FROM crawl_locks WHERE source_id = %s AND locked_at = %s",
                        (source_id, locked_at),
                    )
                    if owners:
                        owner_kind = owners[0][2]
                        if owner_kind == BLANK_DESC_ENRICH_RUN_KIND:
                            # Enrich must not rewrite listing cadence / failure counters.
                            # Assume refusal on takeover: 24h listing floor after a hang.
                            self._floor_next_run_for_enrich(
                                cur, source_id, refused=True
                            )
                        else:
                            # Lost run: count toward consecutive_failures / pause (T2-06
                            # infra class is for DB blips, not lock-expiry takeover).
                            self._update_source(
                                cur, source_id, outcome="fail", run_status="fail",
                                message=EXPIRED_MESSAGE, counts={}, health=health,
                            )
                conn.commit()
                logger.warning(
                    "[orchestrator] Took over an expired lock for source %s (%d running rows)",
                    source_id, len(running),
                )
                return True
            except psycopg2.errors.LockNotAvailable:
                conn.rollback()
                return False
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    def _begin(self, source_id: str, scheduled: bool):
        """Acquire, resolving a conflict: the live run's id, or a takeover of an expired lock."""
        for _attempt in range(3):
            run_id, started, reason = self._acquire(source_id, scheduled)
            if started or reason == "not due":
                return run_id, started
            lock = self._read_lock(source_id)
            if lock is None:
                continue
            _locked_at, expired, live_run = lock
            if not expired:
                return live_run, False
            # Taken over: acquire again. Not taken over: the lock is live again or busy; re-read.
            self._take_over(source_id, None)
        return None, False

    async def begin_run(self, source: Dict, *, scheduled: bool = False):
        """Lock the source and insert the running row. A live lock returns its open run's id."""
        return await asyncio.to_thread(self._begin, source["id"], scheduled)

    def _update_source(
        self,
        cur,
        source_id,
        *,
        outcome,
        run_status,
        message,
        counts,
        health=None,
        refused=False,
        failure_class=None,
    ):
        """Update the source from its fresh row, under that row's lock. Inside the caller's tx.

        outcome: 'success', 'fail', or 'interrupted'. An interruption is counted only when the
        source's previous run was interrupted too. refused: the source refused or challenged the
        crawl, so its next scheduled run is at least REFUSAL_WAIT away, whatever else applies.

        T2-06: empty listings bump consecutive_empty (and every third empty counts as one
        source failure without resetting the failure streak). Infra failures do not increment
        consecutive_failures. Refusal and source failures still pause after 5.

        C-8: the next run follows the source's rate of new jobs, or its custom frequency,
        and is at most 3 days away while the source has jobs. health is unused and kept
        for callers that still pass it.
        """
        from app.failure_class import (
            FAILURE_INFRA,
            FAILURE_REFUSAL,
            classify_failure_class,
            is_empty_listing,
        )

        cur.execute(
            """
            SELECT status, crawl_frequency_days, org_type, consecutive_failures,
                   consecutive_nochange, last_crawl_status,
                   COALESCE(consecutive_empty, 0)
            FROM sources WHERE id = %s FOR NO KEY UPDATE
            """,
            (source_id,),
        )
        row = cur.fetchone()
        if row is None:
            return
        status, freq_days, org_type, failures, nochange, last_status, empty = row
        failures = failures or 0
        nochange = nochange or 0
        empty = empty or 0
        inserted = counts.get("inserted", 0) or 0
        updated = counts.get("updated", 0) or 0
        found = counts.get("found", 0) or 0

        # A deleted source is not crawled again (W-52): its last run is recorded, but not as a
        # failure, so a source added again keeps the counts it had when it was deleted.
        if (outcome == "interrupted" and last_status != "interrupted") or status == "deleted":
            cur.execute(
                """
                UPDATE sources SET last_crawl_status = %s, last_crawl_message = %s,
                       updated_at = NOW()
                WHERE id = %s
                """,
                (run_status, message, source_id),
            )
            return

        fclass = classify_failure_class(
            status=run_status,
            message=message,
            refused=refused,
            explicit=failure_class,
        )

        if outcome == "success":
            if is_empty_listing(found=found, status=run_status, message=message):
                empty += 1
                # Do not reset consecutive_failures on empty success (T2-06).
                nochange = nochange + 1 if inserted == 0 and updated == 0 else 0
                if empty >= EMPTY_FAILURE_STREAK and empty % EMPTY_FAILURE_STREAK == 0:
                    failures += 1
                    run_status = "fail"
                    note = "Empty listing three times in a row"
                    message = f"{message}; {note}" if message else note
                    fclass = "source"
            else:
                empty = 0
                failures = 0
                nochange = nochange + 1 if inserted == 0 and updated == 0 else 0
        else:
            # Hard fail: leave empty streak unchanged; infra never alone pauses.
            nochange = 0
            if fclass == FAILURE_INFRA:
                if "(infra)" not in (message or "").lower():
                    message = f"{message} (infra)" if message else "(infra)"
            else:
                failures += 1
        cadence = self._cadence_inputs(cur, source_id)
        next_run_at = self.compute_next_run(freq_days, org_type, failures, cadence=cadence)
        # Floor only when the crawl budget marked refused (not message text alone).
        if refused:
            next_run_at = max(next_run_at, datetime.utcnow() + REFUSAL_WAIT)
        new_status = status
        if failures >= 5 and status == "active":
            new_status = "paused"
            message = f"{message} (auto-paused after 5 failures)"
        cur.execute(
            """
            UPDATE sources SET
                last_crawled_at = NOW(),
                last_crawl_status = %s,
                last_crawl_message = %s,
                consecutive_failures = %s,
                consecutive_nochange = %s,
                consecutive_empty = %s,
                next_run_at = %s,
                status = %s,
                updated_at = NOW()
            WHERE id = %s
            """,
            (
                run_status,
                message,
                failures,
                nochange,
                empty,
                next_run_at,
                new_status,
                source_id,
            ),
        )

    def _record_lifecycle(self, cur, run_id, result: Dict, *, active_at_start) -> Dict:
        """Store the run's completeness and whether it counts, inside its ownership-checked finish.

        Whether the crawl counts as evidence of absence is recorded on the run itself, never read
        from extraction_logs (contract §6, B4 record). Returns the record.
        """
        record = run_lifecycle(
            result,
            active_at_start=active_at_start,
            matched_active=result.get("matched_active") or 0,
        )
        stop = record["listing_stop"]
        if stop is not None:
            stop = redact_text(stop)[:300]
        # Fingerprint only when the listing was complete (W-39); never backfill older runs.
        listing_hash = None
        listing_id_count = None
        if record["listing_complete"] is True:
            raw_hash = result.get("listing_ids_hash")
            raw_count = result.get("listing_id_count")
            if (
                isinstance(raw_hash, str)
                and raw_hash
                and isinstance(raw_count, int)
                and raw_count > 0
            ):
                listing_hash = raw_hash[:64]
                listing_id_count = raw_count
        cur.execute(
            """
            UPDATE crawl_logs SET
                listing_complete = %s,
                listing_expected = %s,
                listing_stop = %s,
                valid_count = %s,
                observed = %s,
                failed_saves = %s,
                unrecorded = %s,
                matched_active = %s,
                counted = %s,
                listing_ids_hash = %s,
                listing_id_count = %s
            WHERE id = %s
            """,
            (
                record["listing_complete"],
                record["listing_expected"],
                stop,
                record["valid_count"],
                record["observed"],
                record["failed_saves"],
                record["unrecorded"],
                record["matched_active"],
                record["counted"],
                listing_hash,
                listing_id_count,
                run_id,
            ),
        )
        return record

    def _record_expiry(
        self, cur, source_id, run_id, *, counted, successful_read, returned: int,
        not_open=(),
    ):
        """Expire by absence when this run counts (contract §6), inside its finish, and record
        what it expired and returned. A failed expiry is rolled back alone and recorded empty:
        the run's own record still stands, and the next counting run expires what this missed.

        D-7 unread suppress clears on a successful read (ok/warn with jobs seen), not only on
        a counting crawl — otherwise never-counting boards stay hidden forever.
        While the per-job confirmation rule is on, only the hidden jobs in not_open (the ids
        this run saw) are restored. _finish passes the ids seen open too, for a job hidden
        between the save's read and its write.

        Returns (expired_ids, unsuppressed_ids). Unsuppress ids go on the crawl result so
        finish_run can notify URL_UPDATED without racing another run on self.
        """
        expired = 0
        expired_ids: list = []
        unsuppressed_ids: list = []
        if counted is True:
            cur.execute("SAVEPOINT run_expiry")
            try:
                expired_ids = expire_absent(cur, source_id)
                expired = len(expired_ids)
                cur.execute("RELEASE SAVEPOINT run_expiry")
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT run_expiry")
                logger.error(
                    "[orchestrator] Expiry by absence failed for run %s: %s",
                    run_id, redact_exception(exc),
                )
                expired = None
                expired_ids = []
        if counted is True or successful_read:
            cur.execute("SAVEPOINT run_unsuppress")
            try:
                if rule_switched_on():
                    unsuppressed_ids = restore_seen(cur, source_id, not_open)
                else:
                    unsuppressed_ids = unsuppress_source(cur, source_id)
                cur.execute("RELEASE SAVEPOINT run_unsuppress")
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT run_unsuppress")
                logger.error(
                    "[orchestrator] D-7 unsuppress failed for run %s: %s",
                    run_id, redact_exception(exc),
                )
                unsuppressed_ids = []
        cur.execute(
            "UPDATE crawl_logs SET expired = %s, returned = %s WHERE id = %s",
            (expired, returned, run_id),
        )
        return expired_ids, list(unsuppressed_ids)

    def _floor_next_run_for_enrich(self, cur, source_id, *, refused: bool) -> None:
        """On WAF refuse only: floor listing next_run by 24h.

        Enrich success must not slide next_run_at (autopilot would starve listings).
        Quiet between enriches is enforced from crawl_logs ages in _acquire_enrich.
        """
        if not refused:
            return
        # Interval as text so psycopg2 does not need an adapted timedelta type.
        floor = f"{int(REFUSAL_WAIT.total_seconds())} seconds"
        cur.execute(
            """
            UPDATE sources SET
                next_run_at = GREATEST(
                    COALESCE(next_run_at, NOW()),
                    NOW() + (%s)::interval
                ),
                updated_at = NOW()
            WHERE id = %s
            """,
            (floor, source_id),
        )

    def _finish(self, source_id, run_id, result: Dict, *, mode: str, health=None) -> bool:
        """Close the run if it is still ours. False, with nothing written, when it is not.

        mode: 'normal', 'interrupted' (shutdown), 'no_slot' (manual run that never started),
        or 'enrich' (blank-desc fill: refuse floors next_run; success does not slide it).
        """
        counts = result.get("counts", {}) or {}
        terminal_status = result.get("status", "unknown")
        message = result.get("message") or "Crawl completed"
        # Autopilot refuse_wait keys on "refused:" in the stored message; keep that marker
        # when timeout/cancel/error replaced the crawler text but budget.refused stayed true.
        if mode == "enrich" and result.get("refused") and "refused:" not in message.lower():
            message = f"refused: {message}"
            result["message"] = message
        conn = self._get_db_conn()
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    cur.execute("SET LOCAL lock_timeout = '30s'")
                    cur.execute(
                        """
                        UPDATE crawl_logs SET
                            duration_ms = %s,
                            found = %s,
                            inserted = %s,
                            updated = %s,
                            skipped = %s,
                            status = %s,
                            message = %s
                        WHERE id = %s AND status = 'running'
                        RETURNING id, active_at_start
                        """,
                        (
                            result.get("duration_ms", 0) or 0,
                            counts.get("found", 0),
                            counts.get("inserted", 0),
                            counts.get("updated", 0),
                            counts.get("skipped", 0),
                            terminal_status,
                            message,
                            run_id,
                        ),
                    )
                    owned = cur.fetchone()
                    if owned is None:
                        conn.rollback()
                        logger.warning(
                            "[orchestrator] Run %s no longer owns source %s; nothing written",
                            run_id, source_id,
                        )
                        return False
                    record = self._record_lifecycle(
                        cur, run_id, result, active_at_start=owned[1]
                    )
                    successful_read = is_successful_read(
                        status=terminal_status,
                        valid=int(record.get("valid_count") or 0),
                        observed=int(record.get("observed") or 0),
                    )
                    seen_hidden = {}
                    if rule_switched_on():
                        seen_hidden["not_open"] = result.get("restore_ids") or ()
                    expired_ids, unsuppressed_ids = self._record_expiry(
                        cur,
                        source_id,
                        run_id,
                        counted=record["counted"],
                        successful_read=successful_read,
                        returned=int(result.get("returned") or 0),
                        **seen_hidden,
                    )
                    result["expired_ids"] = expired_ids
                    result["unsuppressed_ids"] = unsuppressed_ids
                    # Only this run's own lock: the one taken in the same transaction as its row.
                    cur.execute(
                        """
                        DELETE FROM crawl_locks
                        WHERE source_id = %s
                          AND locked_at = (SELECT ran_at FROM crawl_logs WHERE id = %s)
                        """,
                        (source_id, run_id),
                    )
                    if mode == "enrich":
                        # Refuse → 24h listing floor. Success: no next_run slide (quiet via logs).
                        # Never touch failures / nochange / last_crawl_* / status.
                        self._floor_next_run_for_enrich(
                            cur,
                            source_id,
                            refused=bool(result.get("refused")),
                        )
                    elif mode != "no_slot":
                        from app.failure_class import classify_failure_class

                        if mode == "interrupted":
                            outcome = "interrupted"
                        elif terminal_status in {"fail", "failed"}:
                            outcome = "fail"
                        else:
                            outcome = "success"
                        failure_class = classify_failure_class(
                            status=terminal_status,
                            message=message,
                            refused=bool(result.get("refused")),
                            explicit=result.get("failure_class"),
                        )
                        self._update_source(
                            cur, source_id, outcome=outcome, run_status=terminal_status,
                            message=message, counts=counts, health=health,
                            refused=bool(result.get("refused")),
                            failure_class=failure_class,
                        )
                conn.commit()
                return True
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    async def finish_run(self, source: Dict, run_id, result: Dict, *, mode: str = "normal"):
        """Ownership-checked finish, off the event loop. Retried once; then left to recovery."""
        source_id = source["id"]
        for attempt in (1, 2):
            try:
                ok = await asyncio.to_thread(
                    self._finish, source_id, run_id, result, mode=mode, health=None
                )
                if ok and db_connect.process_role() == db_connect.ROLE_CRAWLER:
                    await self._hand_over(
                        f"the {mode} finish of {source.get('org_name') or source_id}",
                        origin="enrich" if mode == "enrich" else "crawl",
                        source_id=source_id,
                        run_id=run_id,
                        changed=crawl_changed_catalogue(result),
                        expired_ids=list(result.get("expired_ids") or ()),
                        updated_ids=list(result.get("created_ids") or ())
                        + list(result.get("updated_ids") or ())
                        + list(result.get("returned_ids") or ())
                        + list(result.get("unsuppressed_ids") or ()),
                    )
                    return ok
                # W-42: whole open-job facts map, only after a successful commit.
                if ok:
                    expired_ids = list(result.get("expired_ids") or ())
                    if expired_ids:
                        from app.public_search_index import drop_ids_or_schedule_rebuild

                        drop_ids_or_schedule_rebuild(expired_ids)
                    try:
                        from app.catalogue_rebuild import schedule_catalogue_rebuild

                        schedule_catalogue_rebuild(
                            True, changed=crawl_changed_catalogue(result)
                        )
                    except Exception as exc:
                        logger.error(
                            "[orchestrator] catalogue rebuild schedule failed for %s: %s",
                            source.get("org_name"),
                            redact_exception(exc),
                        )
                    try:
                        from app.search_indexing import schedule_notify_after_finish
                        # D-7: unsuppress after a successful read → URL_UPDATED;
                        # expiry (absence) → URL_DELETED (same as before).
                        schedule_notify_after_finish(
                            updated_ids=list(result.get("created_ids") or ())
                            + list(result.get("updated_ids") or ())
                            + list(result.get("returned_ids") or ())
                            + list(result.get("unsuppressed_ids") or ()),
                            deleted_ids=list(result.get("expired_ids") or ()),
                            succeeded=True,
                        )
                    except Exception as exc:
                        logger.error(
                            "[orchestrator] search-indexing notify schedule failed for %s: %s",
                            source.get("org_name"),
                            redact_exception(exc),
                        )
                return ok
            except Exception:
                logger.error(
                    "[orchestrator] Error finishing crawl for %s (attempt %d)",
                    source.get("org_name"), attempt, exc_info=True,
                )
                if attempt == 2:
                    raise

    async def _close_run(self, source: Dict, run: RunHandle, result: Dict, mode: str):
        await run.wait_for_saves()
        counts = result.setdefault("counts", {})
        for name, value in run.saved.items():
            if not counts.get(name):
                counts[name] = value
        result["matched_active"] = run.matched_active()
        result["returned"] = len(run.returned)
        result["created_ids"] = list(run.created)
        result["updated_ids"] = list(
            dict.fromkeys(
                list(result.get("updated_ids") or ()) + list(run.updated)
            )
        )
        result["returned_ids"] = list(run.returned)
        if rule_switched_on():
            result["restore_ids"] = sorted(run.not_open | run.seen_active)
        try:
            await self.finish_run(source, run.token, result, mode=mode)
        except Exception:
            logger.error(
                "[orchestrator] Run %s for %s left to recovery", run.token, source.get("org_name")
            )

    async def execute_run(self, source: Dict, run_id, *, deadline: Optional[float] = None):
        """Crawl as the owner of run_id, within its time limit, then finish it.

        deadline is a loop.time() value measured from when the lock was taken. A cancellation
        (shutdown) records the run as interrupted through a shielded finish.
        """
        loop = asyncio.get_running_loop()
        if deadline is None:
            deadline = loop.time() + self.time_limit.total_seconds()
        run = RunHandle(run_id, source["id"])
        # A crawl's log lines carry its run ID, not the ID of the admin request that started it.
        # This task runs in its own copy of the context, so the request's ID is untouched.
        REQUEST_ID.set(f"run-{run_id}")
        mode = "normal"
        started = loop.time()
        result = _failed_result("Crawl ended without a result")
        try:
            async with asyncio.timeout_at(deadline):
                result = await self.crawl_source(source, run)
        except TimeoutError:
            minutes = int(self.time_limit.total_seconds() // 60)
            result = _failed_result(f"Timed out after {minutes} minutes")
        except asyncio.CancelledError:
            mode = "interrupted"
            result = _interrupted_result(SHUTDOWN_MESSAGE)
            raise
        except Exception as exc:
            logger.error(
                "[orchestrator] Crawl failed for %s: %s", source.get("org_name"),
                redact_exception(exc), exc_info=True,
            )
            result = _failed_result(stored_text(exc, 500))
        finally:
            if not result.get("duration_ms"):
                result["duration_ms"] = int((loop.time() - started) * 1000)
            closing = asyncio.ensure_future(self._close_run(source, run, result, mode))
            self._closing.add(closing)
            closing.add_done_callback(self._closing.discard)
            await asyncio.shield(closing)

    def _track(self, coro) -> asyncio.Task:
        with db_connect.budget("crawler"):
            task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _keep_closing(self, coro) -> asyncio.Future:
        closing = asyncio.ensure_future(coro)
        self._closing.add(closing)
        closing.add_done_callback(self._closing.discard)
        return closing

    async def _begin_owned(self, source: Dict, *, scheduled: bool):
        """begin_run that survives cancellation: the acquire's thread commits regardless, so a
        cancelled caller (shutdown) closes a run it started, writing nothing to the source.
        """
        acquiring = asyncio.ensure_future(self.begin_run(source, scheduled=scheduled))
        try:
            return await asyncio.shield(acquiring)
        except asyncio.CancelledError:
            self._keep_closing(self._close_unstarted(source, acquiring))
            raise

    async def _close_unstarted(self, source: Dict, acquiring: asyncio.Future):
        try:
            run_id, started = await acquiring
            if started:
                await self.finish_run(
                    source, run_id, _interrupted_result(SHUTDOWN_MESSAGE), mode="no_slot"
                )
        except Exception:
            logger.error(
                "[orchestrator] Run for %s begun during shutdown left to recovery",
                source.get("org_name"), exc_info=True,
            )

    async def start_manual_run(self, source: Dict):
        """Take the lock now and return its run id; the crawl waits for a slot in the background.

        A duplicate request returns the open run. If no slot frees in time, the run ends
        interrupted and writes nothing to the source.
        """
        loop = asyncio.get_running_loop()
        run_id, started = await self._begin_owned(source, scheduled=False)
        if started:
            deadline = loop.time() + self.time_limit.total_seconds()
            self._track(self._manual_run(source, run_id, deadline))
        return run_id, started

    def _acquire_enrich(self, source_id: str):
        """Take the lock for a blank-desc enrich run, or refuse when still in the quiet window.

        Returns (run_id, True, None), (live_run_id, False, 'locked'), or
        (None, False, 'quiet'|'pending'|'not_unicef').
        """
        conn = self._get_db_conn()
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    cur.execute(
                        """
                        INSERT INTO crawl_locks (source_id, locked_at)
                        VALUES (%s, NOW())
                        ON CONFLICT (source_id) DO NOTHING
                        RETURNING source_id
                        """,
                        (source_id,),
                    )
                    if cur.fetchone() is None:
                        conn.rollback()
                        return None, False, "locked"
                    cur.execute(
                        "SELECT status, careers_url FROM sources WHERE id = %s",
                        (source_id,),
                    )
                    row = cur.fetchone()
                    if not row:
                        conn.rollback()
                        return None, False, "missing"
                    status, careers_url = row[0], row[1]
                    if status == "pending_validation":
                        conn.rollback()
                        return None, False, "pending"
                    if status == "deleted":
                        conn.rollback()
                        return None, False, "deleted"
                    if not is_unicef_sites_careers_url(careers_url):
                        conn.rollback()
                        return None, False, "not_unicef"
                    cur.execute(
                        """
                        SELECT EXTRACT(EPOCH FROM (NOW() - ran_at))
                        FROM crawl_logs
                        WHERE source_id = %s
                          AND status IS DISTINCT FROM 'running'
                          AND (message IS NULL OR message <> %s)
                        ORDER BY ran_at DESC
                        LIMIT 1
                        """,
                        (source_id, NO_SLOT_MESSAGE),
                    )
                    age_row = cur.fetchone()
                    if age_row and age_row[0] is not None:
                        age = float(age_row[0])
                        if age < SITES_WAF_ENRICH_QUIET_SECONDS:
                            conn.rollback()
                            return None, False, "quiet"
                    if enrich_quiet(cur, source_id, _utc_now()):
                        conn.rollback()
                        return None, False, "quiet"
                    cur.execute(
                        f"""
                        INSERT INTO crawl_logs (
                            source_id, ran_at, found, inserted, updated,
                            skipped, status, message, active_at_start, run_kind
                        ) VALUES (
                            %s, NOW(), 0, 0, 0, 0, 'running', 'queued',
                            (SELECT COUNT(*) FROM jobs
                             WHERE source_id = %s AND {open_jobs_sql()}),
                            %s
                        )
                        RETURNING id
                        """,
                        (source_id, source_id, BLANK_DESC_ENRICH_RUN_KIND),
                    )
                    run_id = _row_id(cur.fetchone())
                conn.commit()
                return run_id, True, None
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    def _begin_enrich(self, source_id: str):
        """Acquire an enrich lock; a live lock returns its open run without queuing another."""
        for _attempt in range(3):
            run_id, started, reason = self._acquire_enrich(source_id)
            if started or reason in {
                "quiet",
                "pending",
                "deleted",
                "not_unicef",
                "missing",
            }:
                return run_id, started, reason
            lock = self._read_lock(source_id)
            if lock is None:
                continue
            _locked_at, expired, live_run = lock
            if not expired:
                return live_run, False, "locked"
            self._take_over(source_id, None)
        return None, False, "locked"

    async def start_manual_enrich_run(self, source: Dict):
        """Blank-desc enrich on the same per-source lock; mutually exclusive with listing crawl."""
        loop = asyncio.get_running_loop()
        source_id = source["id"]
        run_id, started, reason = await asyncio.to_thread(
            self._begin_enrich, source_id
        )
        if reason == "quiet":
            return None, False, "quiet"
        if reason in {"pending", "deleted", "not_unicef", "missing"}:
            return None, False, reason
        if started:
            # Keep listing run_due from also queueing this source while enrich runs.
            self._queued.add(source_id)
            deadline = loop.time() + self.time_limit.total_seconds()
            task = self._track(self._manual_enrich_run(source, run_id, deadline))
            task.add_done_callback(lambda _t, sid=source_id: self._queued.discard(sid))
        return run_id, started, "locked" if not started else None

    async def _manual_enrich_run(self, source: Dict, run_id, deadline: float):
        loop = asyncio.get_running_loop()
        wait = deadline - loop.time() - MANUAL_MIN_REMAINING.total_seconds()
        try:
            if wait <= 0:
                raise TimeoutError
            async with asyncio.timeout(wait):
                await self.semaphore.acquire()
        except (TimeoutError, asyncio.CancelledError) as exc:
            cancelled = isinstance(exc, asyncio.CancelledError)
            message = SHUTDOWN_MESSAGE if cancelled else NO_SLOT_MESSAGE
            closing = self._keep_closing(
                self.finish_run(
                    source, run_id, _interrupted_result(message), mode="no_slot"
                )
            )
            await asyncio.shield(closing)
            if cancelled:
                raise
            return
        try:
            await self.execute_enrich_run(source, run_id, deadline=deadline)
        finally:
            self.semaphore.release()

    async def execute_enrich_run(self, source: Dict, run_id, *, deadline: Optional[float] = None):
        """Run blank-desc enrich as owner of run_id, then finish with mode=enrich."""
        loop = asyncio.get_running_loop()
        if deadline is None:
            deadline = loop.time() + self.time_limit.total_seconds()
        run = RunHandle(run_id, source["id"])
        REQUEST_ID.set(f"run-{run_id}")
        # Always finish as enrich: refuse floors listing next_run; success does not slide it.
        mode = "enrich"
        result = _failed_result("Enrich ended without a result")
        refused = False
        try:
            async with asyncio.timeout_at(deadline):
                start_time = time.time()
                with crawl_budget() as budget:
                    try:
                        result = await self.html_crawler.enrich_blank_descriptions(
                            source, run
                        )
                        result["duration_ms"] = int((time.time() - start_time) * 1000)
                    finally:
                        # Capture even when timeout/cancel interrupts the await.
                        refused = bool(budget.refused)
                        if refused:
                            result["refused"] = True
        except TimeoutError:
            result = _interrupted_result("Interrupted: enrich time limit")
            if refused:
                result["refused"] = True
        except asyncio.CancelledError:
            result = _interrupted_result(SHUTDOWN_MESSAGE)
            if refused:
                result["refused"] = True
            await self._close_run(source, run, result, mode)
            raise
        except Exception as e:
            logger.error(
                "[orchestrator] Error enriching %s: %s",
                source.get("org_name"),
                redact_exception(e),
            )
            result = {
                "status": "fail",
                "message": stored_text(e, 500),
                "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0},
            }
            if refused:
                result["refused"] = True
        await self._close_run(source, run, result, mode)

    async def _manual_run(self, source: Dict, run_id, deadline: float):
        loop = asyncio.get_running_loop()
        wait = deadline - loop.time() - MANUAL_MIN_REMAINING.total_seconds()
        try:
            if wait <= 0:
                raise TimeoutError
            async with asyncio.timeout(wait):
                await self.semaphore.acquire()
        except (TimeoutError, asyncio.CancelledError) as exc:
            cancelled = isinstance(exc, asyncio.CancelledError)
            message = SHUTDOWN_MESSAGE if cancelled else NO_SLOT_MESSAGE
            closing = self._keep_closing(
                self.finish_run(source, run_id, _interrupted_result(message), mode="no_slot")
            )
            await asyncio.shield(closing)
            if cancelled:
                raise
            return
        try:
            await self.execute_run(source, run_id, deadline=deadline)
        finally:
            self.semaphore.release()

    async def run_source_with_lock(self, source: Dict):
        """Scheduler path: wait for a slot, then take the lock (if still active and due)."""
        loop = asyncio.get_running_loop()
        async with self.semaphore:
            run_id, started = await self._begin_owned(source, scheduled=True)
            if not started:
                if run_id is None:
                    return {
                        "status": "warn",
                        "message": "Source already locked or no longer due",
                        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0},
                        "crawl_run_id": None,
                        "started": False,
                    }
                return {
                    "status": "ok",
                    "message": "Open crawl run",
                    "crawl_run_id": run_id,
                    "started": False,
                }
            deadline = loop.time() + self.time_limit.total_seconds()
            await self.execute_run(source, run_id, deadline=deadline)
            return {"status": "ok", "crawl_run_id": run_id, "started": True}

    async def cleanup_expired_jobs(self) -> Dict:
        """
        Deadline hard deletion is disabled.

        A past application deadline does not remove the job row.
        """
        return {
            'deleted': 0,
            'disabled': True,
            'message': 'Hard deletion of jobs past their deadline is disabled',
        }

    def _daily_pass_prepare(self) -> Optional[Dict]:
        """Deadline expiry + D-7 unread suppress. No outbound shelf probes.

        Runs once per database calendar day; None when today's pass is already done.
        A pass that had to skip rows a crawl was holding is tried again in the next batch.
        """
        conn = self._get_db_conn()
        unread_suppressed: list = []
        d7_ready = False
        counts = {
            "expired_today": 0,
            "unread_suppressed_today": 0,
            "unread_suppressed_open": 0,
        }
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    cur.execute("SELECT CURRENT_DATE")
                    day = cur.fetchone()[0]
                    self._daily_db_day = day
                    after, only = self._daily_after_day, self._daily_only_day
                    if (day == self._daily_pass_day or (after is not None and day <= after)
                            or (only is not None and day != only)):
                        conn.rollback()
                        return None
                    # live and hold raise here when their migration is unavailable, so the
                    # pass is retried and D-7 never runs in their place.
                    check_mode = job_check_effective_mode(cur)
                    replaced = check_mode in (JOB_CHECK_LIVE, JOB_CHECK_HOLD)
                    outcome = daily_pass(cur)
                    d7_ready = d7_columns_ready(cur)
                    # Deadline expiry volume does not need D-7 columns; always measure
                    # so mail is not a fake "closed nothing" while D-7 is still inert.
                    counts = day_counts(cur)
                    if replaced:
                        unread_suppressed = []
                    elif d7_ready:
                        cur.execute("SAVEPOINT d7_extra")
                        try:
                            unread_suppressed = suppress_unread_sources(cur)
                            counts = day_counts(cur)
                            cur.execute("RELEASE SAVEPOINT d7_extra")
                        except Exception as exc:
                            cur.execute("ROLLBACK TO SAVEPOINT d7_extra")
                            logger.warning(
                                "[orchestrator] D-7 unread suppress skipped: %s",
                                redact_exception(exc),
                            )
                            unread_suppressed = []
                    else:
                        unread_suppressed = []
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

        deadline_ids = list(outcome.get("expired_ids") or [])
        unread_ids = list(unread_suppressed)
        prepared = dict(outcome)
        prepared["day"] = day
        prepared["d7_ready"] = bool(d7_ready)
        prepared["deadline_expired_ids"] = deadline_ids
        prepared["unread_suppressed_ids"] = unread_ids
        prepared["immediate_deleted_ids"] = deadline_ids + unread_ids
        prepared["unread_suppressed"] = len(unread_ids)
        prepared["d7_day_counts"] = counts
        if check_mode in (JOB_CHECK_REPORT, JOB_CHECK_LIVE, JOB_CHECK_HOLD):
            prepared["job_check_mode"] = check_mode
        return prepared

    def _daily_pass_job_check(self, mode: str, shelf: Dict) -> Dict:
        """The per-job check run, folded into the shelf result. Never raises.

        What is left of a live run rides on shelf_left and shelf_error, so the daily task
        tries it again. A failed report run is dropped.
        """
        if mode not in (JOB_CHECK_REPORT, JOB_CHECK_LIVE):
            return shelf
        until = self._daily_probe_until
        gone = bool(getattr(self, "_daily_mail_gone", False)) or self._daily_mail_due()
        if mode == JOB_CHECK_REPORT and not gone and (
                shelf.get("shelf_left") or shelf.get("shelf_error")):
            return shelf  # D-7 finishes first
        try:
            from contracts.job_check_run import run_day

            deadline = None if until is None else _utc_now() + timedelta(
                seconds=until - time.monotonic())
            result = run_day(self._get_db_conn, mode=mode, clock=_utc_now,
                             may_continue=self._daily_may_probe, mail_deadline=deadline,
                             mail_gone=gone)
        except Exception as e:
            logger.error("[orchestrator] Per-job check (%s) error: %s", mode,
                         redact_exception(e))
            result = {"left": not gone, "error": not gone}
        merged = dict(shelf)
        left = bool(result.get("left"))
        if mode == JOB_CHECK_REPORT:
            # Only an interruption (stop, lost lease, takeover) leaves a report run open.
            left = left and not result.get("error")
        else:
            merged["job_check_removed_ids"] = (list(result.get("expired_ids") or [])
                                               + list(result.get("hidden_ids") or []))
            merged["updated_ids"] = list(result.get("restored_ids") or [])
            merged["shelf_error"] = bool(shelf.get("shelf_error") or result.get("error"))
        merged["job_check_progress"] = int(result.get("progress") or 0)
        merged["shelf_left"] = bool(shelf.get("shelf_left")) or left
        return merged

    def _daily_pass_apply_shelf(self, *, d7_ready: bool = True, day=None) -> Dict:
        """Re-check apply URLs for shelf-due jobs; page past inconclusive with exclude_ids.

        Stops when a page is short or the probe budget is hit (shelf_left so the next
        batch continues). A listing, apply or unexpected failure leaves shelf_left and
        shelf_error and keeps the ids already committed. Losing the lease or a stop ends
        the probes with shelf_left. Every probed id stays excluded for the database day.
        """
        shelf_expired: list = []
        shelf_extended: list = []
        shelf_inconclusive = 0
        probed_this_call: list[str] = []
        shelf_left = False
        shelf_error = False
        if not d7_ready:
            return {
                "shelf_expired_ids": shelf_expired,
                "shelf_extended_ids": shelf_extended,
                "shelf_expired": 0,
                "shelf_extended": 0,
                "shelf_inconclusive": 0,
                "shelf_left": False,
            }
        if day is not None and day != self._shelf_skip_day:
            self._shelf_skip_day = day
            self._shelf_skip_ids = set()
        try:
            while True:
                if not self._daily_may_probe() or self._daily_mail_due():
                    shelf_left = True
                    break
                exclude = list(self._shelf_skip_ids)
                conn = self._get_db_conn()
                try:
                    try:
                        with conn.cursor() as cur:
                            cur.execute(_STEP_TIMEOUTS_SQL)
                            candidates = list_shelf_due(
                                cur, limit=SHELF_PROBE_LIMIT, exclude_ids=exclude
                            )
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        logger.exception("[orchestrator] D-7 shelf list failed")
                        candidates = []
                        shelf_error = True
                finally:
                    conn.close()
                page = len(candidates)
                candidates = [row for row in candidates if row["id"] not in self._shelf_skip_ids]
                if not candidates:
                    break
                gone_ids: list[str] = []
                keep_ids: list[str] = []
                interrupted = False
                for row in candidates:
                    if not self._daily_may_probe() or self._daily_mail_due():
                        interrupted = True
                        break
                    probed_this_call.append(row["id"])
                    self._shelf_skip_ids.add(row["id"])
                    label = probe_apply_url(row.get("apply_url") or "")
                    if is_gone(label):
                        gone_ids.append(row["id"])
                    elif is_still_there(label):
                        keep_ids.append(row["id"])
                    else:
                        shelf_inconclusive += 1
                if self._daily_stop.is_set():
                    shelf_left = True
                    break
                batch_expired: list = []
                batch_extended: list = []
                if gone_ids or keep_ids:
                    conn2 = self._get_db_conn()
                    try:
                        try:
                            with conn2.cursor() as cur:
                                cur.execute(_STEP_TIMEOUTS_SQL)
                                batch_expired = expire_shelf_gone(cur, gone_ids)
                                batch_extended = extend_shelf_kept(cur, keep_ids)
                            conn2.commit()
                        except Exception:
                            conn2.rollback()
                            logger.exception("[orchestrator] D-7 shelf-life apply failed")
                            batch_expired = []
                            batch_extended = []
                            shelf_error = True
                    finally:
                        conn2.close()
                shelf_expired.extend(batch_expired)
                shelf_extended.extend(batch_extended)
                if shelf_error:
                    break
                if interrupted:
                    shelf_left = True
                    break
                # Keep paging while a full page returned; exclude_ids advances past
                # inconclusive heads so the rest of the due set is still reached.
                if page < SHELF_PROBE_LIMIT:
                    break
                if len(probed_this_call) >= SHELF_PROBE_BUDGET:
                    # More due rows may remain; do not stamp the day so the next batch continues.
                    shelf_left = True
                    break
        except Exception as e:
            logger.error(f"[orchestrator] Daily pass error: {redact_exception(e)}")
            shelf_error = True
        return {
            "shelf_expired_ids": list(shelf_expired),
            "shelf_extended_ids": list(shelf_extended),
            "shelf_expired": len(shelf_expired),
            "shelf_extended": len(shelf_extended),
            "shelf_inconclusive": shelf_inconclusive,
            "shelf_left": shelf_left or shelf_error,
            "shelf_error": shelf_error,
        }

    def _daily_mail_due(self) -> bool:
        """Whether a probe batch should end so the pending mail goes out on time."""
        until = self._daily_probe_until
        return until is not None and time.monotonic() >= until

    def _daily_may_probe(self) -> bool:
        """Whether a shelf probe may start: no stop, and the lease gate _wait_for_lease uses."""
        if self._daily_stop.is_set():
            return False
        if self._lease_task is None or self._lease_ok is None:
            return True
        if not self._lease_ok.is_set():
            return False
        return self._lease_state != LEASE_HELD or self._lease_still_valid()

    def _daily_pass_combine(self, prepared: Dict, shelf: Dict) -> Dict:
        """Merge prepare + shelf apply into the outcome shape callers and mail expect."""
        outcome = dict(prepared)
        outcome.pop("job_check_mode", None)
        day = outcome.pop("day", None)
        d7_ready = bool(outcome.pop("d7_ready", False))
        counts = outcome.pop("d7_day_counts", {}) or {}
        shelf_expired_ids = list(shelf.get("shelf_expired_ids") or [])
        immediate = list(outcome.get("immediate_deleted_ids") or [])
        outcome["shelf_expired_ids"] = shelf_expired_ids
        outcome["shelf_expired"] = int(shelf.get("shelf_expired") or 0)
        outcome["shelf_extended"] = int(shelf.get("shelf_extended") or 0)
        outcome["shelf_inconclusive"] = int(shelf.get("shelf_inconclusive") or 0)
        outcome["shelf_error"] = bool(shelf.get("shelf_error") or False)
        outcome["shelf_left"] = bool(shelf.get("shelf_left") or False) or outcome["shelf_error"]
        outcome["expired_ids"] = immediate + shelf_expired_ids
        if "job_check_progress" in shelf:
            outcome["job_check_progress"] = shelf["job_check_progress"]
        if "job_check_removed_ids" in shelf:
            outcome["job_check_removed_ids"] = list(shelf["job_check_removed_ids"])
            outcome["updated_ids"] = list(shelf.get("updated_ids") or [])
            outcome["expired_ids"] = outcome["expired_ids"] + outcome["job_check_removed_ids"]
        outcome["d7_counts"] = {
            **counts,
            "d7_ready": d7_ready,
            "shelf_expired": outcome["shelf_expired"],
            "shelf_extended": outcome["shelf_extended"],
            "shelf_inconclusive": outcome["shelf_inconclusive"],
        }
        earlier = self._last_d7_mail if day is not None and day == self._d7_mail_day else {}
        self._last_d7_mail = dict(outcome["d7_counts"])
        for key in _SHELF_MAIL_KEYS:
            self._last_d7_mail[key] += int(earlier.get(key) or 0)
        self._d7_mail_day = day
        # Stamp the day only when deadline leftovers and shelf drain are both clear.
        if (
            day is not None
            and not outcome.get("left")
            and not outcome.get("shelf_left")
        ):
            self._daily_pass_day = day
        logger.info(
            "[orchestrator] Daily pass for %s: %d expired by deadline, %d shelf-life, "
            "%d unread-suppressed, %d descriptions dropped, %d left for the next round",
            day,
            outcome.get("expired") or 0,
            outcome["shelf_expired"],
            outcome.get("unread_suppressed") or 0,
            outcome.get("descriptions_dropped") or 0,
            outcome.get("left") or 0,
        )
        return outcome

    def _write_signal(self, **signal) -> Optional[str]:
        """One catalogue_signals row on its own connection, committed and closed."""
        from app.catalogue_rebuild import write_catalogue_signal

        conn = self._get_db_conn()
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    signal_id = write_catalogue_signal(cur, **signal)
                conn.commit()
                return signal_id
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    async def _hand_over(self, what: str, **signal) -> None:
        """Role crawler: hand a change to the website as one signal row, in place of the index
        drop, the catalogue pass and the notices. Never raises: the crawl's own result is
        committed already and is never redone for its signal."""
        try:
            await asyncio.to_thread(self._write_signal, **signal)
        except psycopg2.errors.UndefinedTable:
            if not getattr(self, "_signal_no_table_logged", False):
                self._signal_no_table_logged = True
                logger.error(
                    "[orchestrator] catalogue signal not written after %s: no catalogue_signals"
                    " table (S-2); the website will not see this process's changes", what,
                )
        except Exception as e:
            logger.error(
                "[orchestrator] catalogue signal not written after %s: %s",
                what, redact_exception(e),
            )

    def _signal_table_state(self) -> Optional[bool]:
        """Whether catalogue_signals exists; None when the database cannot be asked."""
        try:
            conn = self._get_db_conn(retries=1, timeout=LEASE_CONNECT_TIMEOUT)
        except Exception as e:
            logger.warning(
                "[orchestrator] Could not check for the catalogue_signals table (%s); starting"
                " the scheduler, and each signal reports a missing table itself",
                redact_exception(e),
            )
            return None
        try:
            with conn.cursor() as cur:
                cur.execute(SIGNAL_TABLE_SQL)
                return bool(cur.fetchone()[0])
        except Exception as e:
            logger.warning(
                "[orchestrator] Could not check for the catalogue_signals table (%s); starting"
                " the scheduler, and each signal reports a missing table itself",
                redact_exception(e),
            )
            return None
        finally:
            db_connect.end_open_transaction(conn)
            with contextlib.suppress(Exception):
                conn.close()

    def _notify_daily_deleted(self, deleted_ids: list) -> None:
        """Meilisearch drop + Google/IndexNow URL_DELETED for hide/expire ids."""
        ids = [str(x) for x in deleted_ids if x]
        if not ids:
            return
        try:
            from app.public_search_index import drop_ids_or_schedule_rebuild

            drop_ids_or_schedule_rebuild(ids)
        except Exception:
            logger.exception(
                "[orchestrator] search-index drop failed after daily pass deletes"
            )
        try:
            from app.search_indexing import schedule_notify_after_finish

            schedule_notify_after_finish(deleted_ids=ids, succeeded=True)
        except Exception:
            logger.exception(
                "[orchestrator] search-indexing notify schedule failed after daily pass"
            )

    def _notify_daily_restored(self, restored_ids: list) -> None:
        """URL_UPDATED for jobs the per-job check restored."""
        ids = [str(x) for x in restored_ids if x]
        if not ids:
            return
        try:
            from app.search_indexing import schedule_notify_after_finish

            schedule_notify_after_finish(updated_ids=ids, succeeded=True)
        except Exception:
            logger.exception(
                "[orchestrator] search-indexing notify schedule failed after daily restore"
            )

    def _schedule_catalogue_after_daily_pass(self, outcome: dict) -> None:
        """Arm title-facts → landings → search rebuild when the daily pass changed caches."""
        if not daily_pass_changed_catalogue(outcome):
            return
        try:
            from app.catalogue_rebuild import schedule_catalogue_rebuild

            schedule_catalogue_rebuild(True, changed=True)
        except Exception as exc:
            logger.error(
                "[orchestrator] catalogue rebuild schedule failed after daily pass: %s",
                redact_exception(exc),
            )

    def _daily_pass_once(self) -> Optional[Dict]:
        """Full daily pass in one thread (tests). Production uses daily_pass_once for notify order."""
        prepared = self._daily_pass_prepare()
        if prepared is None:
            return None
        d7_ready = bool(prepared.get("d7_ready"))
        mode = prepared.get("job_check_mode")
        if mode in (JOB_CHECK_LIVE, JOB_CHECK_HOLD):
            shelf = {}
        else:
            shelf = self._daily_pass_apply_shelf(
                d7_ready=d7_ready, day=prepared.get("day")
            )
        if mode:
            shelf = self._daily_pass_job_check(mode, shelf)
        return self._daily_pass_combine(prepared, shelf)

    async def daily_pass_once(self) -> Optional[Dict]:
        """Deadline + unread notify URL_DELETED before shelf probes; shelf expires notify after.

        In the crawler role each of those becomes a catalogue signal (S-3), written only when
        something changed, and the last one only when the shelf probes or description drops
        added to what the first already said."""
        prepared = await asyncio.to_thread(self._daily_pass_prepare)
        if prepared is None:
            return None
        crawler = db_connect.process_role() == db_connect.ROLE_CRAWLER
        immediate = list(prepared.get("immediate_deleted_ids") or [])
        # Before outbound shelf probes so indexing is not held behind fetch latency.
        if not crawler:
            self._notify_daily_deleted(immediate)
        elif immediate:
            await self._hand_over("the daily pass", origin="daily_pass", changed=True,
                                  expired_ids=immediate)
        d7_ready = bool(prepared.get("d7_ready"))
        mode = prepared.get("job_check_mode")
        shelf = {}
        if mode not in (JOB_CHECK_LIVE, JOB_CHECK_HOLD):
            try:
                shelf = await asyncio.to_thread(
                    self._daily_pass_apply_shelf,
                    d7_ready=d7_ready,
                    day=prepared.get("day"),
                )
            except Exception as e:
                # The prepare stage is committed: hand it over and leave the day open.
                logger.error(f"[orchestrator] Daily pass error: {redact_exception(e)}")
                shelf = {"shelf_left": True, "shelf_error": True}
        if mode:
            shelf = await asyncio.to_thread(self._daily_pass_job_check, mode, shelf)
        outcome = self._daily_pass_combine(prepared, shelf)
        shelf_ids = (list(outcome.get("shelf_expired_ids") or [])
                     + list(outcome.get("job_check_removed_ids") or []))
        restored = list(outcome.get("updated_ids") or [])
        if not crawler:
            self._notify_daily_deleted(shelf_ids)
            if restored:
                self._notify_daily_restored(restored)
            self._schedule_catalogue_after_daily_pass(outcome)
        elif daily_pass_changed_catalogue(outcome) and (
            shelf_ids or restored or int(outcome.get("descriptions_dropped") or 0) > 0
            or not immediate
        ):
            extra = {"updated_ids": restored} if restored else {}
            await self._hand_over("the daily pass", origin="daily_pass", changed=True,
                                  expired_ids=shelf_ids, **extra)
        return outcome

    def _crawl_health_once(self) -> Optional[Dict]:
        """Daily crawl-health message (W-39 D1). One UTC-day claim in the database."""
        from app.crawl_health import run_crawl_health_once

        conn = self._get_db_conn()
        try:
            return run_crawl_health_once(
                conn, d7_counts=getattr(self, "_last_d7_mail", None) or None,
                expected_day=getattr(self, "_daily_mail_day", None),
            )
        finally:
            conn.close()

    async def crawl_health_once(self) -> Optional[Dict]:
        return await asyncio.to_thread(self._crawl_health_once)

    async def run_due_sources_once(self, wait: bool = True) -> Dict:
        """Queue every due source not already queued in this process.

        The scheduler waits for its round; the admin route returns at once.
        """
        sources = await self.get_due_sources()
        fresh = [s for s in sources if s["id"] not in self._queued]
        # Every selected source counts as attempted, including one already queued here.
        attempted = {str(s["id"]) for s in sources}
        if not fresh:
            logger.info("[orchestrator] No due sources found")
            if wait:
                self._last_round = (attempted, 0)
            return {'queued': 0}

        logger.info(f"[orchestrator] Running {len(fresh)} due sources")
        tasks = []
        for source in fresh:
            source_id = source["id"]
            self._queued.add(source_id)
            task = self._track(self.run_source_with_lock(source))
            task.add_done_callback(lambda _t, sid=source_id: self._queued.discard(sid))
            tasks.append(task)
        if wait:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            started = sum(1 for r in results if isinstance(r, dict) and r.get("started") is True)
            self._last_round = (attempted, started)
        return {'queued': len(fresh)}

    def _recover_once(self) -> Dict:
        """Expired locks taken over (counted once); runs without their lock marked interrupted."""
        conn = self._get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                cur.execute(
                    "SELECT source_id FROM crawl_locks WHERE locked_at < NOW() - %s::interval",
                    (self._lifetime_sql(),),
                )
                expired = [row[0] for row in cur.fetchall()]
                cur.execute(
                    """
                    SELECT r.id, r.source_id FROM crawl_logs r
                    WHERE r.status = 'running' AND r.ran_at < NOW() - %s::interval
                      AND NOT EXISTS (
                          SELECT 1 FROM crawl_locks l
                          WHERE l.source_id = r.source_id AND l.locked_at = r.ran_at)
                    """,
                    (f"{int(ORPHAN_RUN_AGE.total_seconds())} seconds",),
                )
                orphans = cur.fetchall()
            conn.rollback()
        finally:
            conn.close()

        # One source's error (a timeout, a dropped connection) must not stop the others.
        taken = 0
        for source_id in expired:
            try:
                if self._take_over(str(source_id), None):
                    taken += 1
            except Exception:
                logger.error(
                    "[orchestrator] Recovery of source %s failed; retried next round",
                    source_id, exc_info=True,
                )
        marked = 0
        for run_id, source_id in orphans:
            try:
                if self._mark_orphan(str(run_id), str(source_id)):
                    marked += 1
            except Exception:
                logger.error(
                    "[orchestrator] Marking run %s failed; retried next round",
                    run_id, exc_info=True,
                )
        if taken or marked:
            logger.warning(
                "[orchestrator] Recovery: %d expired lock(s) taken over, %d orphaned run(s)",
                taken, marked,
            )
        return {"expired_locks": taken, "orphaned_runs": marked}

    def _mark_orphan(self, run_id: str, source_id: str) -> bool:
        conn = self._get_db_conn()
        try:
            try:
                with conn.cursor() as cur:
                    cur.execute(_STEP_TIMEOUTS_SQL)
                    cur.execute("SET LOCAL lock_timeout = '5s'")
                    cur.execute(
                        "SELECT ran_at FROM crawl_logs WHERE id = %s AND status = 'running'"
                        " FOR UPDATE",
                        (run_id,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        conn.rollback()
                        return False
                    cur.execute(
                        "SELECT 1 FROM crawl_locks WHERE source_id = %s AND locked_at = %s",
                        (source_id, row[0]),
                    )
                    if cur.fetchone() is not None:
                        conn.rollback()
                        return False
                    cur.execute(
                        "UPDATE crawl_logs SET status = 'interrupted', message = %s WHERE id = %s",
                        (ORPHAN_MESSAGE, run_id),
                    )
                conn.commit()
                return True
            except psycopg2.errors.LockNotAvailable:
                conn.rollback()
                return False
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    async def recover_once(self) -> Dict:
        return await asyncio.to_thread(self._recover_once)

    async def recovery_loop(self):
        while self.running:
            try:
                await self.recover_once()
            except Exception as e:
                logger.error(f"[orchestrator] Recovery error: {redact_exception(e)}", exc_info=True)
            await asyncio.sleep(RECOVERY_INTERVAL_SECONDS)

    def _enrich_autopilot_candidates(self) -> List[Dict]:
        """Active UNICEF Sites sources with blank open jobs, when listing is not due."""
        conn = self._get_db_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                cur.execute(
                    f"""
                    SELECT s.id, s.org_name, s.careers_url, s.source_type, s.org_type,
                           s.parser_hint, s.crawl_frequency_days, s.consecutive_failures,
                           s.consecutive_nochange, s.status, s.last_crawl_status,
                           s.next_run_at
                    FROM sources s
                    WHERE s.status = 'active'
                      AND s.next_run_at IS NOT NULL
                      AND s.next_run_at > NOW()
                      AND EXISTS (
                          SELECT 1 FROM jobs j
                          WHERE j.source_id = s.id
                            AND {open_jobs_sql("j")}
                            AND j.apply_url IS NOT NULL
                            AND btrim(j.apply_url) <> ''
                            AND (j.description IS NULL OR btrim(j.description) = '')
                      )
                    ORDER BY s.org_name
                    """
                )
                rows = [dict(row) for row in cur.fetchall()]
            conn.rollback()
        finally:
            conn.close()
        return [row for row in rows if is_unicef_sites_careers_url(row.get("careers_url"))]

    def _enrich_autopilot_zero_streak(self, source_id: str) -> bool:
        """True when the last N fetch-finished enrich runs updated nothing (pause autopilot)."""
        conn = self._get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                cur.execute(
                    """
                    SELECT COALESCE(updated, 0)
                    FROM crawl_logs
                    WHERE source_id = %s
                      AND run_kind = %s
                      AND status IN ('ok', 'warn', 'fail', 'failed')
                      AND (message IS NULL OR message <> %s)
                    ORDER BY ran_at DESC
                    LIMIT %s
                    """,
                    (
                        str(source_id),
                        BLANK_DESC_ENRICH_RUN_KIND,
                        NO_SLOT_MESSAGE,
                        ENRICH_AUTOPILOT_ZERO_STREAK,
                    ),
                )
                rows = [int(r[0] or 0) for r in cur.fetchall()]
            conn.rollback()
        finally:
            conn.close()
        return (
            len(rows) >= ENRICH_AUTOPILOT_ZERO_STREAK
            and all(updated == 0 for updated in rows)
        )

    def _enrich_autopilot_refuse_wait(self, source_id: str) -> bool:
        """True when the latest enrich finished as a WAF refuse inside REFUSAL_WAIT."""
        conn = self._get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                cur.execute(
                    """
                    SELECT EXTRACT(EPOCH FROM (NOW() - ran_at)), message
                    FROM crawl_logs
                    WHERE source_id = %s
                      AND run_kind = %s
                      AND status IS DISTINCT FROM 'running'
                      AND (message IS NULL OR message <> %s)
                    ORDER BY ran_at DESC
                    LIMIT 1
                    """,
                    (str(source_id), BLANK_DESC_ENRICH_RUN_KIND, NO_SLOT_MESSAGE),
                )
                row = cur.fetchone()
                refused_check = enrich_refused(cur, str(source_id), _utc_now())
            conn.rollback()
        finally:
            conn.close()
        if refused_check:
            return True
        if not row or row[0] is None:
            return False
        age = float(row[0])
        message = (row[1] or "").lower()
        return "refused:" in message and age < REFUSAL_WAIT.total_seconds()

    def _enrich_autopilot_check_wait(self, source_id: str) -> bool:
        """True while the autopilot stands down for this source's per-job checks."""
        mode = job_check_configured_mode()
        if mode not in (JOB_CHECK_REPORT, JOB_CHECK_LIVE) or job_check_schema_absent():
            return False
        conn = None
        try:
            conn = self._get_db_conn()
            with conn.cursor() as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                waits = autopilot_waits(cur, source_id, _utc_now())
            conn.rollback()
            return waits
        except Exception as e:
            logger.warning("[orchestrator] Per-job check wait unknown: %s", redact_exception(e))
            return mode == JOB_CHECK_LIVE
        finally:
            if conn is not None:
                conn.close()

    async def enrich_blank_due_once(self) -> Dict:
        """Scheduler: at most one UNICEF blank-desc enrich when env-enabled and eligible."""
        if not blank_desc_enrich_autopilot_enabled():
            return {"started": 0, "reason": "disabled"}
        candidates = await asyncio.to_thread(self._enrich_autopilot_candidates)
        if not candidates:
            return {"started": 0, "reason": "none"}
        source = candidates[0]
        source_id = source["id"]
        if source_id in self._queued:
            return {"started": 0, "reason": "queued"}
        if await asyncio.to_thread(self._enrich_autopilot_refuse_wait, str(source_id)):
            return {"started": 0, "reason": "refused_wait"}
        if await asyncio.to_thread(self._enrich_autopilot_zero_streak, str(source_id)):
            sid = str(source_id)
            if sid not in self._enrich_autopilot_pause_logged:
                logger.warning(
                    "[orchestrator] Blank-desc enrich autopilot paused for %s "
                    "(%d zero-fill enrich runs); use admin Enrich or clear blanks",
                    source.get("org_name"),
                    ENRICH_AUTOPILOT_ZERO_STREAK,
                )
                self._enrich_autopilot_pause_logged.add(sid)
            return {"started": 0, "reason": "paused_zero_fills"}
        self._enrich_autopilot_pause_logged.discard(str(source_id))
        if await asyncio.to_thread(self._enrich_autopilot_check_wait, str(source_id)):
            return {"started": 0, "reason": "job_check_wait"}
        # start_manual_enrich_run reuses listing/enrich locks + quiet gates.
        run_id, started, reason = await self.start_manual_enrich_run(source)
        if started:
            logger.info(
                "[orchestrator] Blank-desc enrich autopilot started for %s run=%s",
                source.get("org_name"),
                run_id,
            )
            return {"started": 1, "run_id": str(run_id)}
        return {"started": 0, "reason": reason or "not_started"}

    def _paused_retry_once(self) -> Optional[Dict]:
        """Activate a capped set of paused sources for a clean weekly probe (T2-06).

        Soft per-process daily cap (MAX_PAUSED_RETRIES_PER_DAY). Selects paused sources
        whose updated_at is at least PAUSED_RETRY_MIN_AGE ago, sets consecutive_failures to
        PAUSED_RETRY_FAILURES (one more source failure pauses again), status active and
        next_run_at=NOW(), stamps last_crawl_message.
        """
        day = datetime.now(timezone.utc).date()
        if self._paused_retry_day != day:
            self._paused_retry_day = day
            self._paused_retry_count = 0
        remaining = MAX_PAUSED_RETRIES_PER_DAY - self._paused_retry_count
        if remaining <= 0:
            return None

        conn = self._get_db_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(_STEP_TIMEOUTS_SQL)
                lasting_filter = ""
                try:
                    cur.execute(
                        """
                        SELECT EXISTS (
                            SELECT 1 FROM information_schema.columns
                            WHERE table_schema = 'public' AND table_name = 'sources'
                              AND column_name = 'lasting_pause')
                        """
                    )
                    ready = cur.fetchone()
                    flag = None
                    if ready is not None:
                        flag = ready["exists"] if isinstance(ready, dict) else ready[0]
                    if flag is True:
                        lasting_filter = " AND lasting_pause IS NOT TRUE"
                except Exception:
                    lasting_filter = ""
                cur.execute(
                    f"""
                    SELECT id, org_name
                    FROM sources
                    WHERE status = 'paused'
                      {lasting_filter}
                      AND (updated_at IS NULL OR updated_at <= NOW() - %s::interval)
                    ORDER BY updated_at NULLS FIRST, id
                    LIMIT %s
                    FOR NO KEY UPDATE SKIP LOCKED
                    """,
                    (f"{int(PAUSED_RETRY_MIN_AGE.total_seconds())} seconds", remaining),
                )
                rows = list(cur.fetchall())
                if not rows:
                    conn.rollback()
                    return None
                ids = [str(row["id"]) for row in rows]
                cur.execute(
                    """
                    UPDATE sources SET
                        status = 'active',
                        consecutive_failures = %s,
                        next_run_at = NOW(),
                        last_crawl_message = %s,
                        updated_at = NOW()
                    WHERE id = ANY(%s::uuid[])
                    """,
                    (PAUSED_RETRY_FAILURES, WEEKLY_PAUSED_RETRY_MESSAGE, ids),
                )
            conn.commit()
            self._paused_retry_count += len(ids)
            summary = {
                "day": day.isoformat(),
                "retried": len(ids),
                "org_names": [row.get("org_name") or str(row["id"]) for row in rows],
            }
            self._last_paused_retry = summary
            logger.info(
                "[orchestrator] Weekly paused retry: activated %s source(s) (%s)",
                len(ids),
                ", ".join(summary["org_names"][:5]),
            )
            return summary
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def paused_retry_once(self) -> Optional[Dict]:
        """Weekly paused-source probe; off the event loop. Never raises into the scheduler."""
        self._paused_retry_failed = False
        try:
            return await asyncio.to_thread(self._paused_retry_once)
        except Exception as e:
            self._paused_retry_failed = True
            logger.error(
                "[orchestrator] Paused-retry error: %s",
                redact_exception(e),
            )
            return None

    def _lease_claim_once(self, check_table: bool, held: bool) -> Dict:
        """One lease claim or renewal on its own connection, committed and closed."""
        with self._lease_db_lock:
            conn = self._get_db_conn(retries=1, timeout=LEASE_CONNECT_TIMEOUT)
            try:
                with conn.cursor() as cur:
                    cur.execute(_LEASE_TIMEOUTS_SQL)
                    outcome = claim_scheduler_lease(
                        cur, self._lease_holder, check_table=check_table, held=held
                    )
                conn.commit()
                return outcome
            except psycopg2.errors.UndefinedTable:
                conn.rollback()
                return {"state": LEASE_NO_TABLE}
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _lease_release_once(self) -> bool:
        with self._lease_db_lock:
            conn = self._get_db_conn(retries=1, timeout=LEASE_CONNECT_TIMEOUT)
            try:
                with conn.cursor() as cur:
                    cur.execute(_LEASE_TIMEOUTS_SQL)
                    released = release_scheduler_lease(cur, self._lease_holder)
                conn.commit()
                return released
            except psycopg2.errors.UndefinedTable:
                conn.rollback()
                return False
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _note_lease(
        self, outcome: Dict, started: float, failure: Optional[BaseException] = None
    ) -> None:
        """Record a claim's outcome, open or close the gate for scheduler rounds, and log each
        change once. `started` is the monotonic time the claim began; `failure` is what a failed
        claim raised."""
        state = outcome["state"]
        before = self._lease_state
        me = self._lease_holder.holder_id
        if state == LEASE_HELD:
            self._lease_valid_until = started + LEASE_TTL_SECONDS
            self._lease_failures = 0
            self._lease_other_logged = None
            if before != LEASE_HELD:
                prior = outcome.get("prior") or {}
                if outcome.get("took_over_dead"):
                    how = f", from {prior.get('holder_id')} whose process is gone"
                elif prior.get("holder_id") and prior.get("holder_id") != me:
                    how = f", from {prior.get('holder_id')} whose lease had lapsed"
                else:
                    how = ""
                logger.info(
                    "[orchestrator] Scheduler lease acquired by %s until %s%s",
                    me, outcome.get("expires_at"), how,
                )
            self._lease_state = LEASE_HELD
            self._lease_acquired = True
            self._open_gate()
        elif state == LEASE_NO_TABLE:
            logger.info(
                "[orchestrator] Scheduler lease: no scheduler_lease table (the held S-2 migration"
                " is not applied); the scheduler runs without a lease, as before"
            )
            self._lease_state = LEASE_NO_TABLE
            self._lease_acquired = False
            self._lease_valid_until = None
            self._open_gate()
        elif state == LEASE_OTHER:
            holder = outcome.get("holder") or {}
            other = holder.get("holder_id")
            if before == LEASE_HELD or self._lease_acquired:
                logger.warning(
                    "[orchestrator] Scheduler lease lost to %s (until %s); no new scheduler"
                    " rounds in this process until it is free",
                    other, holder.get("expires_at"),
                )
            elif other != self._lease_other_logged:
                logger.info(
                    "[orchestrator] Scheduler lease is held by %s until %s; this process does"
                    " not run the scheduler while that holder renews it",
                    other, holder.get("expires_at"),
                )
            self._lease_other_logged = other
            self._lease_failures = 0
            self._lease_state = LEASE_OTHER
            self._lease_acquired = False
            self._lease_valid_until = None
            self._close_gate()
        else:
            self._lease_failures += 1
            if self._lease_failures == 1:
                logger.warning(
                    "[orchestrator] Scheduler lease check failed: %s",
                    redact_exception(failure) if failure is not None else "unknown error",
                )
            if before == LEASE_HELD and self._lease_still_valid():
                return  # still ours on the database for more than one renewal
            if before == LEASE_HELD:
                logger.warning(
                    "[orchestrator] Scheduler lease could not be renewed before it lapses;"
                    " scheduler rounds paused until it can"
                )
            self._lease_state = LEASE_ERROR
            self._lease_valid_until = None
            self._close_gate()

    def _lease_still_valid(self) -> bool:
        until = self._lease_valid_until
        return until is not None and time.monotonic() < until - LEASE_RENEW_SECONDS

    def _open_gate(self) -> None:
        self._lease_paused_since = None
        self._lease_ok.set()

    def _close_gate(self) -> None:
        if self._lease_ok.is_set() or self._lease_paused_since is None:
            self._lease_paused_since = time.monotonic()
        self._lease_ok.clear()

    async def lease_loop(self):
        """Hold the scheduler lease while this process runs (S-2).

        The first check looks the table up once; without it the gate opens for good and the loop
        ends, so the scheduler runs exactly as before the migration. Otherwise the lease is
        renewed every LEASE_RENEW_SECONDS (one statement), or retried that often while another
        process holds it. A claim with no answer within LEASE_CLAIM_TIMEOUT_SECONDS counts as
        failed; the next check waits for that same claim rather than start another. After a
        failed check, retries back off to LEASE_RETRY_MAX_SECONDS (one renewal until the table
        has been found once) unless this process still holds a valid lease.
        """
        check_table = True
        while self.running:
            if self._lease_inflight is None:
                held = self._lease_state == LEASE_HELD
                self._lease_inflight_started = time.monotonic()
                self._lease_inflight = asyncio.ensure_future(
                    asyncio.to_thread(self._lease_claim_once, check_table, held)
                )
            inflight, started = self._lease_inflight, self._lease_inflight_started
            done, _pending = await asyncio.wait({inflight}, timeout=LEASE_CLAIM_TIMEOUT_SECONDS)
            failure: Optional[BaseException] = None
            if inflight in done:
                self._lease_inflight = None
                try:
                    outcome = inflight.result()
                except Exception as e:
                    failure = e
                    outcome = {"state": LEASE_ERROR}
            else:
                failure = TimeoutError(f"no answer within {LEASE_CLAIM_TIMEOUT_SECONDS:g} s")
                outcome = {"state": LEASE_ERROR}
            self._note_lease(outcome, started, failure)
            state = outcome["state"]
            if state == LEASE_NO_TABLE:
                return
            if state == LEASE_ERROR and self._lease_state != LEASE_HELD:
                cap = LEASE_RENEW_SECONDS if check_table else LEASE_RETRY_MAX_SECONDS
                delay = min(LEASE_RENEW_SECONDS * 2 ** (self._lease_failures - 1), cap)
                if delay >= cap and self._lease_failures > 1:
                    since = self._lease_paused_since
                    paused = 0 if since is None else int((time.monotonic() - since) // 60)
                    logger.error(
                        "[orchestrator] Scheduler lease check failed %d times in a row (%s);"
                        " scheduler paused for %d min, next check in %g s",
                        self._lease_failures,
                        redact_exception(failure) if failure is not None else "unknown error",
                        paused, delay,
                    )
            else:
                if state != LEASE_ERROR:
                    check_table = False
                delay = LEASE_RENEW_SECONDS
            await asyncio.sleep(delay)

    def _lease_task_done(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        failure = task.exception()
        if failure is not None:
            logger.error(
                "[orchestrator] Scheduler lease task stopped unexpectedly (%s); scheduler rounds"
                " pause once the last lease runs out", redact_exception(failure),
            )

    async def _wait_for_lease(self) -> None:
        """Return when this process may start a scheduler round: the gate is open and, while the
        lease is held, more than one renewal of it is left since the last successful claim (a
        hung renewal closes the gate before the database lease can lapse). Without a lease task
        (the loop called directly) there is nothing to wait for."""
        if self._lease_task is None or self._lease_ok is None:
            return
        while True:
            await self._lease_ok.wait()
            if self._lease_state != LEASE_HELD or self._lease_still_valid():
                return
            self._close_gate()

    async def _release_lease(self) -> None:
        """Delete this process's lease row on shutdown, so a restart takes it at once. A claim
        still running in its thread may yet commit, so the release waits for it first."""
        inflight = self._lease_inflight
        if not (self._lease_acquired or inflight is not None):
            return
        try:
            with db_connect.budget("crawler"):
                if inflight is not None and not inflight.done():
                    await asyncio.wait({inflight}, timeout=LEASE_RELEASE_TIMEOUT_SECONDS)
                released = await asyncio.wait_for(
                    asyncio.to_thread(self._lease_release_once), LEASE_RELEASE_TIMEOUT_SECONDS
                )
        except Exception as e:
            logger.warning(
                "[orchestrator] Scheduler lease not released (%s); it lapses by itself within"
                " %d s", redact_exception(e), LEASE_TTL_SECONDS,
            )
            return
        self._lease_acquired = False
        self._lease_inflight = None
        self._lease_state = None
        if released:
            logger.info(
                "[orchestrator] Scheduler lease released by %s", self._lease_holder.holder_id
            )

    async def _wait_after_round(self, last_round, periodic_at: Optional[float]) -> float:
        """Seconds to sleep after a round that ended without error (C-6).

        0 when the round started a crawl and the next round would take a due source this one
        did not attempt. Otherwise until the next due time of a source not attempted, at most
        SCHEDULER_INTERVAL_SECONDS, and no later than periodic_at (a monotonic time) when given.
        """
        cap = SCHEDULER_INTERVAL_SECONDS
        if last_round is None or not self.running:
            return cap
        attempted, started = last_round
        attempted = set(attempted) | {str(source_id) for source_id in self._queued}
        try:
            backlog, next_in = await asyncio.to_thread(self._next_due, attempted)
        except Exception as e:
            logger.warning(
                "[orchestrator] Could not read the next due time (%s); waiting %g s",
                redact_exception(e), cap,
            )
            return cap
        if backlog and started > 0:
            return 0
        floor = min(SCHEDULER_MIN_SLEEP_SECONDS, cap)
        wait = cap if next_in is None else next_in + floor
        if periodic_at is not None:
            wait = min(wait, periodic_at - time.monotonic())
        return min(cap, max(floor, wait))

    async def _daily_sleep(self, seconds: float) -> None:
        await asyncio.sleep(max(0.0, seconds))

    async def _daily_gate(self, day) -> bool:
        """Wait for the lease; False once stopping or once `day` (UTC) is over."""
        await self._wait_for_lease()
        return self.running and _utc_now().date() == day

    async def _daily_report(self, state: Dict) -> None:
        """Paused retry, then the crawl-health mail. A failed attempt is tried again later."""
        day = state["day"]
        if not state["paused_done"]:
            if not await self._daily_gate(day):
                return
            self._paused_retry_failed = False
            try:
                await self.paused_retry_once()
                state["paused_done"] = not self._paused_retry_failed
            except Exception as e:
                logger.error(f"[orchestrator] Paused-retry error: {redact_exception(e)}")
        if not state["mail_done"]:
            if not await self._daily_gate(day):
                return
            self._daily_mail_day = day
            try:
                await self.crawl_health_once()
                state["mail_done"] = True
            except Exception as e:
                # Mail must never stop the daily task (W-39 D1).
                logger.error(f"[orchestrator] Crawl-health error: {redact_exception(e)}")
            finally:
                self._daily_mail_day = None
        if not (state["paused_done"] and state["mail_done"]):
            state["report_failures"] += 1
            state["report_at"] = time.monotonic() + _daily_backoff(state["report_failures"])

    async def _daily_batch(self, state: Dict) -> None:
        """One daily pass batch; sets when the next one is due or marks the pass drained."""
        self._daily_db_day = None
        self._daily_after_day = state["after"] if state["db_day"] is None else None
        self._daily_only_day = state["db_day"]
        deadline = state["deadline"]
        pending = not state["mail_done"] and time.monotonic() < deadline
        self._daily_probe_until = deadline if pending else None
        self._daily_mail_gone = not pending
        state["tried"] = True
        outcome = None
        failed = False
        # Shielded, so stop() can wait within its deadline for the batch to hand over what it
        # committed.
        batch = self._daily_batch_task = asyncio.ensure_future(self.daily_pass_once())
        try:
            outcome = await asyncio.shield(batch)
        except asyncio.CancelledError:
            batch.add_done_callback(lambda done: done.cancelled() or done.exception())
            raise
        except Exception as e:
            logger.error(f"[orchestrator] Daily pass error: {redact_exception(e)}")
            failed = True
        finally:
            self._daily_after_day = None
            self._daily_only_day = None
            self._daily_probe_until = None
            self._daily_mail_gone = False
        db_day = self._daily_db_day
        now = time.monotonic()
        if state["db_day"] is not None and db_day is not None and db_day != state["db_day"]:
            # The database moved on: leave that day to the next cycle.
            state["drained"] = True
            return
        if state["db_day"] is None and db_day is not None:
            if state["after"] is not None and db_day <= state["after"]:
                state["rollover_waits"] += 1
                state["batch_at"] = now + _daily_backoff(
                    state["rollover_waits"], DAILY_ROLLOVER_RETRY_SECONDS)
                return
            state["db_day"] = db_day
        if failed or (outcome is not None and outcome.get("shelf_error")):
            state["failures"] += 1
            state["batch_at"] = now + _daily_backoff(state["failures"])
            return
        state["failures"] = 0
        if outcome is None or not (outcome.get("left") or outcome.get("shelf_left")):
            state["drained"] = True
            return
        if _daily_made_progress(outcome) or not self._daily_may_probe():
            state["stalls"] = 0
            state["batch_at"] = now + DAILY_BATCH_PAUSE_SECONDS
        else:
            # Rows a crawl keeps holding: wait longer each time they stay put.
            state["stalls"] += 1
            state["batch_at"] = now + _daily_backoff(state["stalls"], DAILY_BATCH_PAUSE_SECONDS)

    async def _daily_day(self, day, after):
        """Drain one UTC day's pass and report it. Returns the database day it worked on."""
        midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1)
        state = self._daily_state
        if state is None or state["day"] != day:
            started = time.monotonic()
            before_midnight = ((midnight - _utc_now()).total_seconds()
                               - DAILY_MAIL_BEFORE_MIDNIGHT_SECONDS)
            state = self._daily_state = {
                "day": day, "after": after, "db_day": None, "drained": False, "tried": False,
                "deadline": started + max(0.0, min(DAILY_MAIL_DEADLINE_SECONDS, before_midnight)),
                "batch_at": started, "failures": 0, "stalls": 0, "rollover_waits": 0,
                "paused_done": False, "mail_done": False, "report_at": started,
                "report_failures": 0,
            }
            self._last_d7_mail = {}
            self._d7_mail_day = None
        deadline = state["deadline"]
        while await self._daily_gate(day):
            now = time.monotonic()
            reported = state["paused_done"] and state["mail_done"]
            due_now = state["drained"] or (state["tried"] and now >= deadline)
            if not reported and due_now and now >= state["report_at"]:
                await self._daily_report(state)
                continue
            if state["drained"] and reported:
                break
            if not state["drained"] and now >= state["batch_at"]:
                await self._daily_batch(state)
                continue
            due = []
            if not state["drained"]:
                due.append(state["batch_at"])
            if not reported:
                due.append(state["report_at"] if state["drained"]
                           else max(state["report_at"], deadline))
            left_today = (midnight - _utc_now()).total_seconds()
            await self._daily_sleep(min(min(due) - now, left_today))
        return state["db_day"]

    async def daily_loop(self):
        """C-7: the daily pass, paused retry and crawl-health mail, at start and after each
        00:00 UTC, only while this process holds the scheduler lease."""
        after = None
        try:
            while self.running:
                await self._wait_for_lease()
                if not self.running:
                    break
                day = _utc_now().date()
                try:
                    db_day = await self._daily_day(day, after)
                except Exception as e:
                    logger.error(f"[orchestrator] Daily pass error: {redact_exception(e)}")
                    await self._daily_sleep(DAILY_ERROR_BACKOFF_MAX_SECONDS)
                    continue
                if db_day is not None:
                    after = db_day
                next_start = (datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
                              + timedelta(days=1, seconds=DAILY_TASK_OFFSET_SECONDS))
                wait = (next_start - _utc_now()).total_seconds()
                while wait > 0 and self.running:
                    await self._daily_sleep(wait)
                    wait = (next_start - _utc_now()).total_seconds()
        finally:
            self._daily_stop.set()

    async def scheduler_loop(self):
        """Background scheduler loop with resilient error handling"""
        logger.info("[orchestrator] Scheduler started")

        consecutive_errors = 0
        max_consecutive_errors = 5
        periodic_ran_at: Optional[float] = None

        while self.running:
            # S-2: a round starts only while this process may run the scheduler (lease_loop).
            await self._wait_for_lease()
            if not self.running:
                break
            # C-6: the enrich autopilot runs on the first round, then at most once an interval.
            # C-7: the daily pass, paused retry and mail run in daily_loop.
            now = time.monotonic()
            periodic = (periodic_ran_at is None
                        or now - periodic_ran_at >= PERIODIC_TASKS_INTERVAL_SECONDS)
            if periodic:
                periodic_ran_at = now
            self._last_round = None
            try:
                await self.run_due_sources_once()
                consecutive_errors = 0
            except psycopg2.OperationalError as e:
                consecutive_errors += 1
                logger.error(
                    f"[orchestrator] Database error (attempt {consecutive_errors}"
                    f"/{max_consecutive_errors}): {redact_exception(e)}"
                )
                if consecutive_errors >= max_consecutive_errors:
                    consecutive_errors = 0
                    await asyncio.sleep(SCHEDULER_INTERVAL_SECONDS * 2)
                    continue
            except Exception as e:
                consecutive_errors += 1
                logger.error(f"[orchestrator] Scheduler error: {redact_exception(e)}", exc_info=True)
                if consecutive_errors >= max_consecutive_errors:
                    consecutive_errors = 0
                    await asyncio.sleep(SCHEDULER_INTERVAL_SECONDS * 2)
                    continue

            if periodic:
                try:
                    await self.enrich_blank_due_once()
                except Exception as e:
                    logger.error(
                        "[orchestrator] Blank-desc enrich autopilot error: %s",
                        redact_exception(e),
                        exc_info=True,
                    )
                # Counted from the end of the autopilot, so it does not come round sooner.
                periodic_ran_at = time.monotonic()

            wait = SCHEDULER_INTERVAL_SECONDS
            if consecutive_errors == 0:
                # A round that skipped the periodic tasks wakes in time for them.
                periodic_at = None if periodic else (
                    periodic_ran_at + PERIODIC_TASKS_INTERVAL_SECONDS)
                wait = await self._wait_after_round(self._last_round, periodic_at)
            await asyncio.sleep(wait)

        logger.info("[orchestrator] Scheduler stopped")

    async def start(self):
        """Start the recovery timer and the scheduler, side by side; both are safe concurrently.
        The scheduler's rounds wait for the scheduler lease (S-2); recovery does not.
        Role web never starts it; role crawler starts it only where its signals can be stored."""
        role = db_connect.process_role()
        if not runs_scheduler(role):
            logger.warning(
                "[orchestrator] Scheduler not started: AIDJOBS_PROCESS_ROLE=web (the crawl"
                " program runs it)"
            )
            return
        if os.getenv("AIDJOBS_DISABLE_SCHEDULER", "").lower() == "true":
            logger.info("[orchestrator] Scheduler disabled by AIDJOBS_DISABLE_SCHEDULER")
            return
        if role == db_connect.ROLE_CRAWLER:
            with db_connect.budget("crawler"):
                table = await asyncio.to_thread(self._signal_table_state)
            if table is False:
                logger.error(
                    "[orchestrator] Scheduler not started: AIDJOBS_PROCESS_ROLE=crawler needs the"
                    " catalogue_signals table (S-2), or the website would never see its changes"
                )
                return

        self.running = True
        self._daily_stop.clear()
        self._lease_ok = asyncio.Event()
        self._lease_state = None
        self._lease_failures = 0
        self._lease_inflight = None
        self._lease_paused_since = time.monotonic()
        with db_connect.budget("crawler"):
            self._recovery_task = asyncio.ensure_future(self.recovery_loop())
            self._lease_task = asyncio.ensure_future(self.lease_loop())
            self._lease_task.add_done_callback(self._lease_task_done)
            self._scheduler_task = asyncio.ensure_future(self.scheduler_loop())
            self._daily_task = asyncio.ensure_future(self.daily_loop())
        logger.info("[orchestrator] Scheduler task created")

    async def stop(self):
        """Stop new crawls; cancel running ones, which record interrupted; wait up to a deadline.
        Then give back the scheduler lease."""
        self.running = False
        self._daily_stop.set()
        logger.info("[orchestrator] Scheduler stopping...")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + SHUTDOWN_DEADLINE_SECONDS
        for task in (self._scheduler_task, self._daily_task, self._recovery_task,
                     self._lease_task):
            if task is not None:
                task.cancel()
        for task in list(self._tasks):
            task.cancel()
        pending = set(self._tasks) | set(self._closing)
        while pending:
            remaining = deadline - loop.time()
            if remaining <= 0:
                logger.warning(
                    "[orchestrator] %d crawl(s) not closed by the shutdown deadline;"
                    " left to recovery", len(pending),
                )
                break
            _done, pending = await asyncio.wait(pending, timeout=remaining)
            pending |= set(self._closing)
        batch = self._daily_batch_task
        if batch is not None and not batch.done():
            done, _pending = await asyncio.wait({batch}, timeout=max(0, deadline - loop.time()))
            if not done:
                logger.warning(
                    "[orchestrator] The daily pass batch was still running at the shutdown"
                    " deadline"
                )
        await self._release_lease()


def _failed_result(message: str) -> Dict:
    return {
        "status": "fail",
        "message": message,
        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0},
        "duration_ms": 0,
    }


def _interrupted_result(message: str) -> Dict:
    return {
        "status": "interrupted",
        "message": message,
        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0},
        "duration_ms": 0,
    }


# Global instance
_orchestrator: Optional[CrawlerOrchestrator] = None


def get_orchestrator(db_url: str) -> CrawlerOrchestrator:
    """Get or create orchestrator instance"""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = CrawlerOrchestrator(db_url)
    return _orchestrator


def current_orchestrator() -> Optional[CrawlerOrchestrator]:
    """This process's orchestrator, or None if nothing has built one; never builds one."""
    return _orchestrator


async def start_scheduler(db_url: str):
    """Start the crawler scheduler (call from FastAPI startup)"""
    orchestrator = get_orchestrator(db_url)
    await orchestrator.start()


async def stop_scheduler():
    """Stop the crawler scheduler (call from FastAPI shutdown)"""
    global _orchestrator
    if _orchestrator:
        await _orchestrator.stop()
