#!/usr/bin/env python3
"""Read-only J5-style measure of US domestic nonprofit cohort share."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.open_job import open_jobs_sql  # noqa: E402

NONPROFIT_RE = re.compile(r"nonprofit|non-profit|not-for-profit|\bnpo\b", re.I)
CHARITY_RE = re.compile(r"\bcharit", re.I)


def _classified(org_type, org_name) -> bool:
    ot = (org_type or "").strip().lower()
    if ot in {"ngo", "ingo", "foundation", "charity"}:
        return True
    name = org_name or ""
    return bool(NONPROFIT_RE.search(name) or CHARITY_RE.search(name))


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
                       COALESCE(s.org_type, '') AS org_type
                FROM jobs j
                JOIN sources s ON s.id = j.source_id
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
    cohort = [r for r in us if (r["org_type"] or "").strip().lower() != "un" and _classified(r["org_type"], r["org_name"])]
    blank_us = [r for r in us if not (r["org_type"] or "").strip() and not _classified(r["org_type"], r["org_name"])]
    print(f"open_jobs={total}")
    print(f"orgs={len({r['org_name'] for r in rows})}")
    print(f"us_located={len(us)} share={len(us)/total:.1%}" if total else "us_located=0")
    print(f"us_domestic_nonprofit={len(cohort)} orgs={len({r['org_name'] for r in cohort})} share={len(cohort)/total:.1%}" if total else "cohort=0")
    print(f"un_on_us={len(un_us)}")
    print(f"blank_org_type_us_outside_cohort_jobs={len(blank_us)} orgs={len({r['org_name'] for r in blank_us})}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
