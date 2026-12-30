"""Mode and shared SQL of the per-job confirmation rule (contract §6, 31 December 2026).

``MODE`` is the constant in code. The environment override ``AIDJOBS_JOB_CHECK_HOLD``, set on
both ``aidjobs-backend`` and ``aidjobs-crawler``, can only make the rule safer: ``live`` becomes
``hold`` and ``report`` becomes ``off``. Without the migration ``report`` acts as ``off``.

Callers that only need to know whether D-7 is replaced use :func:`rule_switched_on`, which
reads no database, so a missing migration or a failed lookup never brings D-7 back.
"""
from __future__ import annotations

import logging
import os

from contracts.d7 import UNREAD_SUPPRESS_REASON
from contracts.open_job import open_jobs_sql

logger = logging.getLogger(__name__)

OFF = "off"
REPORT = "report"
LIVE = "live"
HOLD = "hold"
MODES = (OFF, REPORT, LIVE, HOLD)

# Changed only by an approved pull request.
MODE = REPORT

OVERRIDE_ENV = "AIDJOBS_JOB_CHECK_HOLD"
_OVERRIDE_OFF = frozenset({"", "0", "false", "no", "off"})
_SAFER = {LIVE: HOLD, REPORT: OFF, HOLD: HOLD, OFF: OFF}

CHECK_AFTER_DAYS = 7
HIDE_AFTER_DAYS = 14
EXPIRE_AFTER_DAYS = 30
HIDDEN_RECHECK_DAYS = 7

HIDDEN_REASON = UNREAD_SUPPRESS_REASON

SCHEMA_READY_SQL = """
    SELECT to_regclass('public.job_check_days') IS NOT NULL
       AND EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('public.jobs')
              AND attname = 'last_confirmed_at'
              AND NOT attisdropped
       ) AS ready
"""

# Only a positive answer is kept: the column and table do not go away under a running process.
_schema_ready: bool | None = None


class SchemaMissing(RuntimeError):
    """``live`` or ``hold`` was asked for and the migration is not applied."""


def override_active() -> bool:
    """Any value other than an explicit 'off' holds the rule, so a typing slip is safe."""
    return os.getenv(OVERRIDE_ENV, "").strip().lower() not in _OVERRIDE_OFF


def configured_mode() -> str:
    """The constant with the override applied. Reads no database."""
    mode = MODE
    if mode not in MODES:
        raise ValueError(f"unknown per-job check mode {mode!r}")
    return _SAFER[mode] if override_active() else mode


def rule_switched_on() -> bool:
    """True in ``live`` and ``hold``: D-7 is replaced and crawl restore is per job."""
    return configured_mode() in (LIVE, HOLD)


def _first(row):
    if row is None:
        return None
    if isinstance(row, dict):
        return next(iter(row.values()))
    return row[0]


def schema_ready(cursor) -> bool:
    """Whether ``jobs.last_confirmed_at`` and ``job_check_days`` exist.

    Runs inside the caller's transaction under a savepoint. A failed lookup raises, after
    rolling back to the savepoint.
    """
    global _schema_ready
    if _schema_ready is not None:
        return _schema_ready
    cursor.execute("SAVEPOINT job_check_schema")
    try:
        cursor.execute(SCHEMA_READY_SQL)
        ready = _first(cursor.fetchone()) is True
        cursor.execute("RELEASE SAVEPOINT job_check_schema")
    except Exception:
        cursor.execute("ROLLBACK TO SAVEPOINT job_check_schema")
        raise
    if ready:
        _schema_ready = True
    return ready


def effective_mode(cursor) -> str:
    """The mode the daily run works in.

    ``off`` touches no database. ``report`` without the migration, or when the lookup fails,
    is ``off``. ``live`` and ``hold`` raise :class:`SchemaMissing` or the lookup's own error.
    """
    mode = configured_mode()
    if mode == OFF:
        return OFF
    if mode == REPORT:
        try:
            return REPORT if schema_ready(cursor) else OFF
        except Exception as exc:
            logger.warning("[job_check] schema lookup failed; report mode stays off (%s)",
                           type(exc).__name__)
            return OFF
    if not schema_ready(cursor):
        raise SchemaMissing(f"per-job check mode {mode} needs its migration")
    return mode


def schema_known_absent() -> bool:
    """True when a test pinned the migration absent; lets callers skip a connection."""
    return _schema_ready is False


def set_schema_ready_for_tests(ready: bool | None) -> None:
    global _schema_ready
    _schema_ready = ready


def _p(alias: str) -> str:
    return f"{alias}." if alias else ""


def confirmed_at_sql(alias: str = "j") -> str:
    """The later of the last sighting and the last per-job confirmation."""
    p = _p(alias)
    return f"GREATEST(COALESCE({p}last_seen_at, {p}created_at), {p}last_confirmed_at)"


def hidden_marker_sql(alias: str = "j") -> str:
    """The reversible system suppression this rule shares with D-7."""
    p = _p(alias)
    return (f"({p}deleted_at IS NOT NULL AND {p}deleted_by = 'system'"
            f" AND {p}deletion_reason = '{HIDDEN_REASON}')")


def hidden_job_sql(alias: str = "j") -> str:
    """A job hidden only by this rule that would otherwise be open."""
    p = _p(alias)
    otherwise = open_jobs_sql(alias).replace(f"{p}deleted_at IS NULL", f"{p}deleted_at IS NOT NULL")
    return f"({hidden_marker_sql(alias)} AND {otherwise})"
