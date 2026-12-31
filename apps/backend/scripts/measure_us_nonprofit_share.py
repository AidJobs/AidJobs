#!/usr/bin/env python3
"""Read-only measure of US domestic nonprofit cohort share (EIN-verified, D-3).

T2-07 / D-8: also prints raw vs org+title+place-deduped cohort size for the
3,000 gate (``COUNT_DEDUPE_ALGORITHM_ID``). Does not change public hub counts.

The gate count holds only cohort jobs seen recently (confirmed less than 14 UTC calendar
days ago, the age at which the per-job rule hides a job) and leaves out roster-like titles.
The cohort lines above it still describe every open job of the cohort.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts import job_check_mode  # noqa: E402
from contracts.count_dedupe import (  # noqa: E402
    COUNT_DEDUPE_ALGORITHM_ID,
    CountDedupeAlgorithmMismatch,
    deduped_count,
)
from contracts.open_job import open_jobs_sql  # noqa: E402
from contracts.roster import is_roster_title  # noqa: E402
from contracts.us_nonprofit_cohort import is_us_domestic_nonprofit  # noqa: E402

SEEN_RECENTLY_DAYS = job_check_mode.HIDE_AFTER_DAYS

HAS_CONFIRMED_COLUMN_SQL = """
    SELECT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = to_regclass('public.jobs')
          AND attname = 'last_confirmed_at'
          AND NOT attisdropped
    ) AS present
"""


def has_confirmed_column(cur) -> bool:
    """Whether jobs.last_confirmed_at exists; before its migration only sightings count."""
    cur.execute(HAS_CONFIRMED_COLUMN_SQL)
    row = cur.fetchone()
    return bool(row and row["present"])


def open_rows_sql(has_column: bool) -> str:
    confirmed = (job_check_mode.confirmed_at_sql("j") if has_column
                 else "COALESCE(j.last_seen_at, j.created_at)")
    return f"""
                SELECT j.id::text, j.country_iso, j.org_name,
                       j.organisation_id::text AS organisation_id,
                       j.title, j.location_raw,
                       j.first_seen_at, j.last_seen_at,
                       {confirmed} AS confirmed_at,
                       COALESCE(s.org_type, '') AS org_type,
                       o.ein AS ein,
                       o.excluded_reason AS excluded_reason
                FROM jobs j
                JOIN sources s ON s.id = j.source_id
                LEFT JOIN organisations o ON o.id = j.organisation_id
                WHERE {open_jobs_sql("j")}
                  AND s.status IS DISTINCT FROM 'deleted'
                """


def _utc_day(value: datetime):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).date()


def seen_recently(confirmed_at, now: datetime) -> bool:
    """Confirmed less than SEEN_RECENTLY_DAYS UTC calendar days before ``now``."""
    if confirmed_at is None:
        return False
    return (_utc_day(now) - _utc_day(confirmed_at)).days < SEEN_RECENTLY_DAYS


def gate_rows(rows, now: datetime):
    """(rows the gate counts, how many were not seen recently, how many were roster-like)."""
    kept, stale, roster = [], 0, 0
    for row in rows:
        if is_roster_title(row.get("title")):
            roster += 1
        elif not seen_recently(row.get("confirmed_at"), now):
            stale += 1
        else:
            kept.append(row)
    return kept, stale, roster


def main() -> int:
    url = (os.environ.get("AIDJOBS_READONLY_DB_URL") or os.environ.get("DATABASE_URL") or "").strip()
    if not url:
        raise SystemExit("AIDJOBS_READONLY_DB_URL or DATABASE_URL required")
    import psycopg2
    from psycopg2.extras import RealDictCursor
    conn = psycopg2.connect(url, connect_timeout=15)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(open_rows_sql(has_confirmed_column(cur)))
            rows = list(cur.fetchall())
    finally:
        conn.close()
    total = len(rows)
    us = [r for r in rows if (r["country_iso"] or "").strip().upper() == "US"]
    un_us = [r for r in us if (r["org_type"] or "").strip().lower() == "un"]
    cohort = [
        r
        for r in us
        if is_us_domestic_nonprofit(
            country_iso=r["country_iso"],
            org_type=r["org_type"],
            ein=r.get("ein"),
            excluded_reason=r.get("excluded_reason"),
        )
    ]
    blank_us = [
        r
        for r in us
        if not (r["org_type"] or "").strip()
        and not is_us_domestic_nonprofit(
            country_iso=r["country_iso"],
            org_type=r["org_type"],
            ein=r.get("ein"),
            excluded_reason=r.get("excluded_reason"),
        )
    ]
    print(f"open_jobs={total}")
    print(f"orgs={len({r['org_name'] for r in rows})}")
    print(f"us_located={len(us)} share={len(us)/total:.1%}" if total else "us_located=0")
    print(
        f"us_domestic_nonprofit={len(cohort)} orgs={len({r['org_name'] for r in cohort})} "
        f"share={len(cohort)/total:.1%}"
        if total
        else "cohort=0"
    )
    print(f"un_on_us={len(un_us)}")
    print(
        f"blank_org_type_us_outside_cohort_jobs={len(blank_us)} "
        f"orgs={len({r['org_name'] for r in blank_us})}"
    )
    # T2-07 gate count: raw cohort rows vs D-8 org+title+place dedupe.
    counted, stale, roster = gate_rows(cohort, datetime.now(timezone.utc))
    print(
        f"gate_excluded_not_recent={stale} gate_excluded_roster={roster} "
        f"seen_recently_days={SEEN_RECENTLY_DAYS}"
    )
    try:
        gate_deduped = deduped_count(counted, algorithm_id=COUNT_DEDUPE_ALGORITHM_ID)
    except CountDedupeAlgorithmMismatch as exc:
        print(f"gate_count_error={exc}")
        return 1
    print(f"gate_count_raw={len(counted)}")
    print(
        f"gate_count_deduped={gate_deduped} "
        f"algorithm={COUNT_DEDUPE_ALGORITHM_ID}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
