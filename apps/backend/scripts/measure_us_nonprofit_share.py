#!/usr/bin/env python3
"""Read-only measure of US domestic nonprofit cohort share (EIN-verified, D-3).

T2-07 / D-8: also prints raw vs org+title+place-deduped cohort size for the
3,000 gate (``COUNT_DEDUPE_ALGORITHM_ID``). Does not change public hub counts.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.count_dedupe import (  # noqa: E402
    COUNT_DEDUPE_ALGORITHM_ID,
    CountDedupeAlgorithmMismatch,
    deduped_count,
)
from contracts.open_job import open_jobs_sql  # noqa: E402
from contracts.us_nonprofit_cohort import is_us_domestic_nonprofit  # noqa: E402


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
            cur.execute(
                f"""
                SELECT j.id::text, j.country_iso, j.org_name,
                       j.organisation_id::text AS organisation_id,
                       j.title, j.location_raw,
                       j.first_seen_at, j.last_seen_at,
                       COALESCE(s.org_type, '') AS org_type,
                       o.ein AS ein,
                       o.excluded_reason AS excluded_reason
                FROM jobs j
                JOIN sources s ON s.id = j.source_id
                LEFT JOIN organisations o ON o.id = j.organisation_id
                WHERE {open_jobs_sql("j")}
                  AND s.status IS DISTINCT FROM 'deleted'
                """
            )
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
    try:
        gate_deduped = deduped_count(cohort, algorithm_id=COUNT_DEDUPE_ALGORITHM_ID)
    except CountDedupeAlgorithmMismatch as exc:
        print(f"gate_count_error={exc}")
        return 1
    print(f"gate_count_raw={len(cohort)}")
    print(
        f"gate_count_deduped={gate_deduped} "
        f"algorithm={COUNT_DEDUPE_ALGORITHM_ID}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
