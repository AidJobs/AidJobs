"""Crawl restore under the per-job confirmation rule (contract §6 and §8 Case C; plan 8.8).

In ``live`` and ``hold`` the finish of a counting crawl or successful read restores only the
hidden jobs that crawl saw, and the observation path may match such a job. Administrative
suppression, every other suppression and the jobs of deleted sources are left alone. Deleting
a source keeps this rule's marker on jobs already hidden, so the source's status is read too.

Runs inside the caller's transaction.
"""
from __future__ import annotations

import logging

from contracts import job_check_mode
from contracts.open_job import is_open

logger = logging.getLogger(__name__)

# FOR KEY SHARE waits for a delete of the source in progress and holds a later one back until
# the finish commits, as a save does (contracts.run_ownership).
RESTORE_SEEN_SQL = f"""
    UPDATE jobs j
    SET deleted_at = NULL,
        deleted_by = NULL,
        deletion_reason = NULL
    WHERE j.source_id = %(source_id)s
      AND j.id = ANY(%(ids)s::uuid[])
      AND {job_check_mode.hidden_job_sql("j")}
      AND j.source_id IN (
            SELECT s.id FROM sources s
            WHERE s.id = %(source_id)s AND s.status IS DISTINCT FROM 'deleted'
            FOR KEY SHARE
      )
    RETURNING j.id::text
"""

HIDDEN_OBSERVABLE_COLUMNS = (
    "id", "apply_url", "status", "deadline", "deleted_at", "deleted_by", "deletion_reason",
)

# Status and deadline are judged by is_restorable, on the run's day.
HIDDEN_OBSERVABLE_SQL = f"""
    SELECT j.id, j.apply_url, j.status, j.deadline, j.deleted_at, j.deleted_by,
           j.deletion_reason
    FROM jobs j
    JOIN sources s ON s.id = j.source_id
    WHERE j.source_id = %s
      AND s.status IS DISTINCT FROM 'deleted'
      AND {job_check_mode.hidden_marker_sql("j")}
"""

RESTORABLE_IDS_SQL = f"""
    SELECT j.id::text
    FROM jobs j
    JOIN sources s ON s.id = j.source_id
    WHERE j.source_id = %s
      AND s.status IS DISTINCT FROM 'deleted'
      AND {job_check_mode.hidden_job_sql("j")}
"""

# Every job carrying the marker, passed deadlines included: the save path may store an
# extended deadline on such a job.
MARKED_IDS_SQL = f"""
    SELECT j.id::text
    FROM jobs j
    JOIN sources s ON s.id = j.source_id
    WHERE j.source_id = %s
      AND s.status IS DISTINCT FROM 'deleted'
      AND {job_check_mode.hidden_marker_sql("j")}
"""

# Appended to the writer's UPDATE ... WHERE id = %s of a job hidden by the rule.
STILL_HIDDEN_SQL = (
    f" AND jobs.source_id = %s AND {job_check_mode.hidden_marker_sql('jobs')}"
    " AND EXISTS (SELECT 1 FROM sources s WHERE s.id = jobs.source_id"
    " AND s.status IS DISTINCT FROM 'deleted')"
    " RETURNING jobs.id"
)

# A confirmation belongs to the address that was checked.
CLEAR_CONFIRMED_SQL = (
    "last_confirmed_at = CASE WHEN apply_url IS DISTINCT FROM %s"
    " THEN NULL ELSE last_confirmed_at END"
)


def _first(row):
    return next(iter(row.values())) if isinstance(row, dict) else row[0]


def restore_seen(cursor, source_id, job_ids) -> list[str]:
    """Clear the rule's marker on those of ``job_ids`` that belong to the source and would
    otherwise be open. Returns the ids restored."""
    ids = sorted({str(job_id) for job_id in job_ids or ()})
    if not ids:
        return []
    cursor.execute(RESTORE_SEEN_SQL, {"source_id": str(source_id), "ids": ids})
    return [str(_first(row)) for row in cursor.fetchall()]


def hidden_observable_jobs(cursor, source_id) -> list[dict]:
    """The source's jobs carrying the rule's marker, for the observation path."""
    cursor.execute(HIDDEN_OBSERVABLE_SQL, (str(source_id),))
    return [
        dict(row) if isinstance(row, dict) else dict(zip(HIDDEN_OBSERVABLE_COLUMNS, row))
        for row in cursor.fetchall()
    ]


def restorable_ids(cursor, source_id) -> set[str]:
    """Ids of the source's jobs a crawl could restore today."""
    cursor.execute(RESTORABLE_IDS_SQL, (str(source_id),))
    return {str(_first(row)) for row in cursor.fetchall()}


def marked_ids(cursor, source_id) -> set[str]:
    """Ids of the source's jobs carrying the rule's marker, whatever their deadline."""
    cursor.execute(MARKED_IDS_SQL, (str(source_id),))
    return {str(_first(row)) for row in cursor.fetchall()}


def has_marker(job) -> bool:
    """``job_check_mode.hidden_marker_sql`` for a loaded row."""
    return (
        job.get("deleted_at") is not None
        and job.get("deleted_by") == "system"
        and job.get("deletion_reason") == job_check_mode.HIDDEN_REASON
    )


def is_restorable(job, *, today) -> bool:
    """``job_check_mode.hidden_job_sql`` for a loaded row, judged on ``today``."""
    return has_marker(job) and is_open({**job, "deleted_at": None}, today=today)


def saves_content(job, source_id) -> bool:
    """Whether the writer decides this loaded row as Case A or B although it is hidden.
    STILL_HIDDEN_SQL then holds the write to the marker and to a source that is not deleted."""
    return (
        source_id is not None
        and has_marker(job)
        and str(job.get("source_id")) == str(source_id)
        and job_check_mode.rule_switched_on()
    )


def clears_confirmed_at(cursor) -> bool:
    """Whether a writer changing ``apply_url`` clears ``last_confirmed_at``: whenever the
    column exists, so no confirmation outlives its address. A failed lookup fails the write
    only while the rule is switched on."""
    try:
        return job_check_mode.schema_ready(cursor)
    except Exception as exc:
        if job_check_mode.rule_switched_on():
            raise
        logger.warning("[job_check] schema lookup failed; last_confirmed_at left alone (%s)",
                       type(exc).__name__)
        return False
