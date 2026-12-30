"""The crawl lock that per-job checks take on Sites engine hosts (plan section 8.4).

The lock is the source's crawl_locks row without a crawl_logs row. One left by a crash
expires through orchestrator._take_over. Check times live in job_check_days.hosts:
{host: {"locks": {source_id: {"outcome", "checked_at", "refused_at"}}}}.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from contracts import job_check_mode, job_check_select
from contracts import job_check_rules as rules

logger = logging.getLogger(__name__)

# Copies of crawler_v2.job_pages.SITES_WAF_ENRICH_QUIET_SECONDS and orchestrator's
# REFUSAL_WAIT and NO_SLOT_MESSAGE; tests keep them equal.
QUIET = timedelta(seconds=3600)
REFUSED_WAIT = timedelta(hours=24)
NO_SLOT_MESSAGE = "Interrupted: no free crawl slot"
STAND_DOWN_HOUR = 23

_TAKE_SQL = """
    INSERT INTO crawl_locks (source_id, locked_at) VALUES (%s, NOW())
    ON CONFLICT (source_id) DO NOTHING
    RETURNING locked_at
"""
_LAST_CRAWL_SQL = """
    SELECT ran_at FROM crawl_logs
    WHERE source_id = %s AND status IS DISTINCT FROM 'running'
      AND (message IS NULL OR message <> %s)
    ORDER BY ran_at DESC LIMIT 1
"""
_RELEASE_SQL = "DELETE FROM crawl_locks WHERE source_id = %s AND locked_at = %s"


def take(cursor, source_id: str, now: datetime):
    """(locked_at, None) or (None, 'locked' | 'quiet'). The caller commits, or rolls back
    when nothing was taken."""
    cursor.execute(_TAKE_SQL, (source_id,))
    row = cursor.fetchone()
    if row is None:
        return None, "locked"
    cursor.execute(_LAST_CRAWL_SQL, (source_id, NO_SLOT_MESSAGE))
    last = cursor.fetchone()
    if last and last[0] is not None and now - rules.utc(last[0]) < QUIET:
        return None, "quiet"
    return row[0], None


def release(cursor, source_id: str, locked_at) -> None:
    cursor.execute(_RELEASE_SQL, (source_id, locked_at))


def _entries(hosts, source_id):
    for entry in (hosts or {}).values():
        found = (entry.get("locks") or {}).get(str(source_id))
        if found:
            yield found


def _recent(cursor, source_id, key, now, window) -> bool:
    # Whatever the mode: a check made before a hold still counts.
    cursor.execute("SELECT hosts FROM job_check_days WHERE day >= %s",
                   (rules.utc_day(now) - timedelta(days=2),))
    for (hosts,) in cursor.fetchall():
        for entry in _entries(hosts, source_id):
            at = rules.parse(entry.get(key))
            if at is not None and now - at < window:
                return True
    return False


def _available(cursor) -> bool:
    if job_check_mode.MODE == job_check_mode.OFF:
        return False
    try:
        return job_check_mode.schema_ready(cursor)
    except Exception as exc:
        logger.warning("[job_check] schema lookup failed for the enrich wait (%s)",
                       type(exc).__name__)
        return False


def enrich_quiet(cursor, source_id, now: datetime) -> bool:
    """Whether checks of this source ran within the quiet hour."""
    return _available(cursor) and _recent(cursor, source_id, "checked_at", now, QUIET)


def enrich_refused(cursor, source_id, now: datetime) -> bool:
    """Whether a check of this source was refused in the last 24 hours."""
    return _available(cursor) and _recent(cursor, source_id, "refused_at", now, REFUSED_WAIT)


def autopilot_waits(cursor, source_id, now: datetime) -> bool:
    """From 23:00 UTC until the coming run has checked this source, when checks are due."""
    mode = job_check_mode.effective_mode(cursor)
    if mode not in (job_check_mode.REPORT, job_check_mode.LIVE):
        return False
    now = rules.utc(now)
    run_at = now
    if now.hour >= STAND_DOWN_HOUR:
        run_at = (now + timedelta(days=1)).replace(hour=0, minute=1, second=0, microsecond=0)
    day = run_at.date()
    cursor.execute("SELECT state, hosts FROM job_check_days WHERE day = %s", (day,))
    row = cursor.fetchone()
    if row is not None:
        state, hosts = row
        if state != "running":
            return False
        if any(e.get("outcome") for e in _entries(hosts, source_id)):
            return False
    else:
        cursor.execute("SELECT 1 FROM crawl_health_mail WHERE attempted_on = %s", (day,))
        if cursor.fetchone() is not None:
            return False  # that run will be skipped as late
    jobs = job_check_select.load_jobs(cursor, run_at, source_id=source_id)
    if mode == job_check_mode.REPORT:
        from contracts import job_check_report

        jobs = job_check_report.overlay(jobs, job_check_report.load_state(cursor, day))
    plans = (rules.try_plan(j) for j in jobs if rules.is_due(j, day))
    return any(item is not None and item.plan.needs_lock for item in plans)
