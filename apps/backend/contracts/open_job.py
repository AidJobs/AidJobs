"""One definition of an open job (contract §6; technical-debt plan T2-01 step 2).

A job is open when its status is exactly ``active``, ``deleted_at`` is null, and
it has no deadline or its deadline is on or after the day being asked about.

SQL uses the database's ``CURRENT_DATE``. Python uses :func:`server_today` (the
UTC calendar) or a day the caller passes. The host's local clock is not a day
source for this rule.

The visitor's own calendar is an intentional second gate, applied only after
this predicate (the search index's visitor filter and the website's ``isOpen``).
A posting can be open on the server's day and already past on the visitor's day.
That second gate is not part of this predicate.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Mapping

OPEN_JOBS_SQL = (
    "status = 'active' AND deleted_at IS NULL "
    "AND (deadline IS NULL OR deadline >= CURRENT_DATE)"
)


def open_jobs_sql(alias: str = "") -> str:
    """The open-job SQL predicate. ``alias`` prefixes each column (``j`` -> ``j.status``)."""
    if not alias:
        return OPEN_JOBS_SQL
    prefix = f"{alias}."
    return (
        OPEN_JOBS_SQL.replace("status ", f"{prefix}status ")
        .replace("deleted_at ", f"{prefix}deleted_at ")
        .replace("deadline ", f"{prefix}deadline ")
    )


def server_today() -> date:
    """UTC calendar day. Callers that mean today use this, not the host's local day."""
    return datetime.now(timezone.utc).date()


def _as_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


def deadline_on_or_after(deadline, today: date) -> bool:
    """True when ``deadline`` is empty or falls on or after ``today``."""
    stored = _as_date(deadline)
    return stored is None or stored >= today


def is_open(job: Mapping, *, today: date) -> bool:
    """True when ``job`` is in the open set on ``today``.

    Status must be exactly ``active`` (no case folding). ``today`` is required
    so a caller cannot silently use the host's local calendar.
    """
    if job.get("deleted_at") is not None:
        return False
    if job.get("status") != "active":
        return False
    return deadline_on_or_after(job.get("deadline"), today)
