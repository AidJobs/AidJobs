"""D-7 / T2-02: working-end shelf-life, unread-source suppress, day counts.

Beside contracts.expiry (absence + deadline). Expiry still changes lifecycle only;
unread suppress uses deleted_at (moderation) and is reversible.

Unread suppress keys off a **successful read** (ok/warn with jobs seen), not a
counting crawl. Absence expiry still requires counting crawls (contract §6).

Search indexing: callers must pass suppressed and shelf-expired ids as deleted_ids
to schedule_notify_after_finish so Google/IndexNow get URL_DELETED. Do not change
these closing rules only to chase Google quota.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from contracts.open_job import open_jobs_sql

WORKING_END_DAYS = 60
UNREAD_SOURCE_DAYS = 7
SHELF_PROBE_LIMIT = 25
# Cap outbound re-checks per daily pass; leftover due rows retry next day (shelf_left).
SHELF_PROBE_BUDGET = 100
UNREAD_SUPPRESS_REASON = "D-7 unread source"

# Cached per-process: writers and the daily pass skip D-7 columns until migration applied.
_d7_columns_ready: bool | None = None


def d7_columns_ready(cursor) -> bool:
    """True when jobs.first_seen_at exists (W-69 migration applied).

    Uses a savepoint so a failed probe does not abort the caller's transaction.
    """
    global _d7_columns_ready
    if _d7_columns_ready is not None:
        return _d7_columns_ready
    try:
        cursor.execute("SAVEPOINT d7_columns_ready_check")
        try:
            cursor.execute(
                """
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'jobs'
                  AND column_name = 'first_seen_at'
                LIMIT 1
                """
            )
            ready = cursor.fetchone() is not None
            cursor.execute("RELEASE SAVEPOINT d7_columns_ready_check")
        except Exception:
            cursor.execute("ROLLBACK TO SAVEPOINT d7_columns_ready_check")
            ready = False
    except Exception:
        ready = False
    _d7_columns_ready = ready
    return ready


def reset_d7_columns_ready_for_tests() -> None:
    global _d7_columns_ready
    _d7_columns_ready = None


def set_d7_columns_ready_for_tests(ready: bool | None) -> None:
    """Pin the column-ready cache in unit tests (avoids SAVEPOINT noise on fakes)."""
    global _d7_columns_ready
    _d7_columns_ready = ready

# Working end: first_seen (+ migration backfill) or created_at; then + 60 days.
WORKING_END_EXPR = (
    f"COALESCE(j.working_end_at, "
    f"(COALESCE(j.first_seen_at, j.created_at)::date + {WORKING_END_DAYS}))"
)

_UNREAD_SUPPRESSED = (
    f"j.deleted_by = 'system' AND j.deletion_reason = '{UNREAD_SUPPRESS_REASON}'"
)

# Active rows, including those hidden only as D-7 unread suppress (so shelf can
# still expire or extend them in the same daily pass after suppress runs).
_SHELF_VISIBLE = f"(j.deleted_at IS NULL OR ({_UNREAD_SUPPRESSED}))"

# C-8: the jobs that count for scheduling, for the alias j. An open job, or one hidden only
# as D-7 unread suppress that would otherwise be open. Admin suppression does not count.
_OTHERWISE_OPEN = open_jobs_sql("j").replace("j.deleted_at IS NULL", "j.deleted_at IS NOT NULL")
OPEN_OR_UNREAD_SUPPRESSED_SQL = (
    f"(({open_jobs_sql('j')}) OR ({_UNREAD_SUPPRESSED} AND {_OTHERWISE_OPEN}))"
)

SHELF_DUE_WHERE = f"""
    j.status = 'active'
    AND {_SHELF_VISIBLE}
    AND j.deadline IS NULL
    AND {WORKING_END_EXPR} <= CURRENT_DATE
    AND j.apply_url IS NOT NULL
    AND btrim(j.apply_url) <> ''
"""

LIST_SHELF_DUE_SQL = f"""
    SELECT j.id::text AS id, j.apply_url AS apply_url
    FROM jobs j
    WHERE {SHELF_DUE_WHERE}
      AND NOT (j.id = ANY(%(exclude_ids)s::uuid[]))
    ORDER BY {WORKING_END_EXPR} ASC, j.id
    LIMIT %(limit)s
    FOR UPDATE OF j SKIP LOCKED
"""

# May expire an active row, including one hidden only as D-7 unread suppress.
EXPIRE_SHELF_GONE_SQL = f"""
    UPDATE jobs SET status = 'expired', expired_at = NOW(),
        deleted_at = NULL, deleted_by = NULL, deletion_reason = NULL
    WHERE id = ANY(%(ids)s::uuid[])
      AND status = 'active'
      AND deadline IS NULL
      AND (
        deleted_at IS NULL
        OR (deleted_by = 'system' AND deletion_reason = '{UNREAD_SUPPRESS_REASON}')
      )
    RETURNING id::text
"""

EXTEND_SHELF_KEPT_SQL = f"""
    UPDATE jobs
    SET working_end_at = CURRENT_DATE + {WORKING_END_DAYS},
        updated_at = NOW()
    WHERE id = ANY(%(ids)s::uuid[])
      AND status = 'active'
      AND deadline IS NULL
      AND (
        deleted_at IS NULL
        OR (deleted_by = 'system' AND deletion_reason = '{UNREAD_SUPPRESS_REASON}')
      )
    RETURNING id::text
"""

# Successful read (D-7 unread only): we reached the board and saw at least one
# listing row (admitted or observed). Not the same as a counting crawl (absence
# evidence still requires listing_complete + half-match; contract §6).
SUCCESSFUL_READ_CRAWL = """
    c.status IN ('ok', 'warn')
    AND (COALESCE(c.valid_count, 0) + COALESCE(c.observed, 0)) > 0
"""

# Sources with no successful read in N days (or never). Not deleted.
# created_at must also be older than N days so a brand-new source is not suppressed
# before its first successful read.
UNREAD_SOURCES_SQL = f"""
    SELECT s.id
    FROM sources s
    WHERE s.status IS DISTINCT FROM 'deleted'
      AND s.created_at < NOW() - INTERVAL '{UNREAD_SOURCE_DAYS} days'
      AND (
        NOT EXISTS (
            SELECT 1 FROM crawl_logs c
            WHERE c.source_id = s.id
              AND {SUCCESSFUL_READ_CRAWL}
        )
        OR (
            SELECT MAX(c.ran_at) FROM crawl_logs c
            WHERE c.source_id = s.id
              AND {SUCCESSFUL_READ_CRAWL}
        ) < NOW() - INTERVAL '{UNREAD_SOURCE_DAYS} days'
      )
"""

SUPPRESS_UNREAD_SQL = f"""
    UPDATE jobs j
    SET deleted_at = NOW(),
        deleted_by = 'system',
        deletion_reason = '{UNREAD_SUPPRESS_REASON}'
    WHERE {open_jobs_sql("j")}
      AND j.source_id IN ({UNREAD_SOURCES_SQL})
    RETURNING j.id::text
"""

UNSUPPRESS_SOURCE_SQL = f"""
    UPDATE jobs
    SET deleted_at = NULL,
        deleted_by = NULL,
        deletion_reason = NULL
    WHERE source_id = %(source_id)s
      AND deleted_by = 'system'
      AND deletion_reason = '{UNREAD_SUPPRESS_REASON}'
      AND deleted_at IS NOT NULL
    RETURNING id::text
"""

# The status term of the open-job rule alone: a hidden job that has since expired by its
# deadline keeps the marker and is no longer counted as still hidden.
_ACTIVE_STATUS = open_jobs_sql().split(" AND ")[0]

DAY_COUNTS_SQL = f"""
    SELECT
      COUNT(*) FILTER (
        WHERE expired_at::date = CURRENT_DATE
      ) AS expired_today,
      COUNT(*) FILTER (
        WHERE deleted_at::date = CURRENT_DATE
          AND deleted_by = 'system'
          AND deletion_reason = '{UNREAD_SUPPRESS_REASON}'
      ) AS unread_suppressed_today,
      COUNT(*) FILTER (
        WHERE deleted_at IS NOT NULL
          AND deleted_by = 'system'
          AND deletion_reason = '{UNREAD_SUPPRESS_REASON}'
          AND {_ACTIVE_STATUS}
      ) AS unread_suppressed_open
    FROM jobs
"""


def _first(row):
    if row is None:
        return None
    if isinstance(row, dict):
        return next(iter(row.values()))
    return row[0]


def working_end_from_first_seen(first_seen: date | datetime | None) -> date | None:
    """Calendar working end: first_seen date + WORKING_END_DAYS."""
    if first_seen is None:
        return None
    if isinstance(first_seen, datetime):
        day = first_seen.date()
    else:
        day = first_seen
    return day + timedelta(days=WORKING_END_DAYS)


def list_shelf_due(
    cursor,
    *,
    limit: int = SHELF_PROBE_LIMIT,
    exclude_ids: list[str] | None = None,
) -> list[dict[str, str]]:
    """Active no-deadline jobs at or past working end (SKIP LOCKED).

    exclude_ids skips rows already probed this pass so inconclusive results do not
    freeze the front of the queue.
    """
    cursor.execute(
        LIST_SHELF_DUE_SQL,
        {"limit": int(limit), "exclude_ids": list(exclude_ids or [])},
    )
    rows = cursor.fetchall()
    out: list[dict[str, str]] = []
    for row in rows:
        if isinstance(row, dict):
            out.append({"id": str(row["id"]), "apply_url": row["apply_url"]})
        else:
            out.append({"id": str(row[0]), "apply_url": row[1]})
    return out


def expire_shelf_gone(cursor, job_ids: list[str]) -> list[str]:
    """Expire jobs whose employer page was gone at working end."""
    if not job_ids:
        return []
    cursor.execute(EXPIRE_SHELF_GONE_SQL, {"ids": list(job_ids)})
    return [str(_first(row)) for row in cursor.fetchall()]


def extend_shelf_kept(cursor, job_ids: list[str]) -> list[str]:
    """Still on the employer site: push working_end_at by another 60 days from today."""
    if not job_ids:
        return []
    cursor.execute(EXTEND_SHELF_KEPT_SQL, {"ids": list(job_ids)})
    return [str(_first(row)) for row in cursor.fetchall()]


def is_successful_read(*, status: str | None, valid: int, observed: int) -> bool:
    """True when a finished crawl counts as a D-7 'read' of the board.

    ok/warn with at least one admitted or observed row. Failed or empty-of-evidence
    crawls do not. Absence expiry still uses counting_crawl separately.
    """
    if status not in ("ok", "warn"):
        return False
    return int(valid or 0) + int(observed or 0) > 0


def suppress_unread_sources(cursor) -> list[str]:
    """Suppress open jobs on sources with no successful read for UNREAD_SOURCE_DAYS."""
    cursor.execute(SUPPRESS_UNREAD_SQL)
    return [str(_first(row)) for row in cursor.fetchall()]


def unsuppress_source(cursor, source_id) -> list[str]:
    """Clear D-7 unread suppress for one source after a successful read."""
    cursor.execute(UNSUPPRESS_SOURCE_SQL, {"source_id": str(source_id)})
    return [str(_first(row)) for row in cursor.fetchall()]


def day_counts(cursor) -> dict[str, int]:
    """Counts for the daily mail (delete/expire volume kept visible)."""
    cursor.execute(DAY_COUNTS_SQL)
    row = cursor.fetchone()
    if row is None:
        return {
            "expired_today": 0,
            "unread_suppressed_today": 0,
            "unread_suppressed_open": 0,
        }
    if isinstance(row, dict):
        return {k: int(row.get(k) or 0) for k in (
            "expired_today", "unread_suppressed_today", "unread_suppressed_open"
        )}
    return {
        "expired_today": int(row[0] or 0),
        "unread_suppressed_today": int(row[1] or 0),
        "unread_suppressed_open": int(row[2] or 0),
    }


def format_d7_mail_lines(
    *,
    expired_today: int = 0,
    unread_suppressed_today: int = 0,
    unread_suppressed_open: int = 0,
    shelf_expired: int = 0,
    shelf_extended: int = 0,
    shelf_inconclusive: int = 0,
    d7_ready: bool = True,
) -> list[str]:
    """Plain-text lines for crawl-health mail (over-closing volume stays visible)."""
    if not d7_ready:
        # Do not report unread/shelf zeros as if D-7 ran while columns are absent.
        return [
            "D-7 / closing (today, database day):",
            f"  - Expired (all reasons, expired_at today): {expired_today}",
            "  - D-7 shelf-life and unread-source suppress: inactive "
            "(first_seen_at / working_end_at not applied yet).",
            "  - Search engines: deadline expiry still schedules URL_DELETED when jobs expire.",
        ]
    return [
        "D-7 / closing (today, database day):",
        f"  - Expired (all reasons, expired_at today): {expired_today}",
        f"  - Shelf-life re-check: expired {shelf_expired}, extended {shelf_extended}, "
        f"inconclusive {shelf_inconclusive}",
        f"  - Unread-source suppress (new today): {unread_suppressed_today}",
        f"  - Unread-source suppress (still hidden): {unread_suppressed_open}",
        "  - Search engines: expiry and D-7 suppress schedule URL_DELETED "
        "(do not change closing rules only for Google quota).",
    ]
