"""Read-only coverage stats for sector coverage plan §7 (Packages 2+).

Connects as aidjobs_readonly (via scripts/with-readonly-db.ps1), proves
transaction_read_only=on, classifies each open job locally with org-focus merge,
and prints coverage shares including sources_missing_org_focus. Never writes.

Package 4 onboard habit: after each newly activated source, run this script
read-only and treat coverage as incomplete while sources_missing_org_focus > 0
for that source. Prefer a documented post-onboard run over a new CI job.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2.extras import RealDictCursor

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.sector_facts import merge_sector_facts  # noqa: E402
from core.org_focus import LIVE_SOURCE_IDS, lookup_org_focus  # noqa: E402

EXPECTED_ROLE = "aidjobs_readonly"
DEFAULT_CAP = 0  # 0 = all open jobs


def _get_db_url() -> str:
    url = (
        os.environ.get("AIDJOBS_READONLY_DB_URL")
        or os.environ.get("SUPABASE_DB_URL")
        or os.environ.get("DATABASE_URL")
        or ""
    )
    if not url:
        raise RuntimeError(
            "Database URL not set. Run via scripts/with-readonly-db.ps1."
        )
    return url


def _connect_readonly():
    conn = psycopg2.connect(_get_db_url())
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only;")
        ro = cur.fetchone()[0]
        cur.execute("SELECT current_user;")
        user = cur.fetchone()[0]
    if str(ro).lower() != "on":
        conn.close()
        raise RuntimeError(
            f"Expected read-only session, got transaction_read_only={ro}"
        )
    if str(user) != EXPECTED_ROLE:
        conn.close()
        raise RuntimeError(
            f"Expected role {EXPECTED_ROLE}, got current_user={user}"
        )
    return conn, str(user)


def _fetch_open_jobs(conn, cap: int) -> List[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT
                j.id::text AS id,
                j.title,
                j.org_name,
                j.source_id::text AS source_id,
                COALESCE(s.org_name, j.org_name, 'unknown') AS source_name,
                left(j.description, 8000) AS description
            FROM jobs j
            LEFT JOIN sources s ON s.id = j.source_id
            WHERE j.status = 'active'
              AND j.deleted_at IS NULL
              AND (j.deadline IS NULL OR j.deadline >= CURRENT_DATE)
            ORDER BY source_name, j.title, j.id
            """
        )
        rows = [dict(r) for r in cur.fetchall()]
    if cap and cap > 0:
        return rows[:cap]
    return rows


def _fetch_sources(conn) -> List[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT id::text AS id, org_name, status
            FROM sources
            WHERE status IN ('active', 'paused')
            ORDER BY org_name
            """
        )
        return [dict(r) for r in cur.fetchall()]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cap",
        type=int,
        default=DEFAULT_CAP,
        help="Max open jobs to evaluate (0 = all)",
    )
    args = parser.parse_args(argv)

    conn, user = _connect_readonly()
    try:
        sources = _fetch_sources(conn)
        jobs = _fetch_open_jobs(conn, args.cap)
    finally:
        conn.close()

    missing_profiles: List[str] = []
    for src in sources:
        if lookup_org_focus(source_id=src["id"], org_name=src.get("org_name")) is None:
            missing_profiles.append(f"{src['id']} {src.get('org_name')}")

    n = len(jobs)
    with_sector = 0
    with_role = 0
    with_thematic = 0
    provenance = Counter()
    browse_counts = Counter()

    for job in jobs:
        merged = merge_sector_facts(
            job.get("title") or "",
            job.get("description") or "",
            source_id=job.get("source_id"),
            org_name=job.get("org_name") or job.get("source_name"),
        )
        has_sector = bool(merged["sectors"])
        has_role = bool(merged["roles"])
        if has_sector:
            with_sector += 1
            provenance[merged["sector_provenance"] or "none"] += 1
            for s in merged["sectors"]:
                browse_counts[s] += 1
        if has_role:
            with_role += 1
        if has_sector or has_role:
            with_thematic += 1

    def pct(part: int) -> str:
        return f"{(100.0 * part / n):.1f}%" if n else "n/a"

    print(f"role={user} transaction_read_only=on")
    print(f"live_sources={len(sources)} library_ids={len(LIVE_SOURCE_IDS)}")
    print(f"open_jobs_evaluated={n} (cap={args.cap or 'all'})")
    print(f"primary_sector={with_sector}/{n} ({pct(with_sector)}) target>=85%")
    print(f"role_chip={with_role}/{n} ({pct(with_role)}) target>=50%")
    print(
        f"sector_or_role={with_thematic}/{n} ({pct(with_thematic)}) target>=95%"
    )
    print("provenance_counts=" + ",".join(f"{k}:{v}" for k, v in provenance.most_common()))
    print(
        "browse_counts="
        + ",".join(f"{k}:{v}" for k, v in browse_counts.most_common())
    )
    if missing_profiles:
        print(f"sources_missing_org_focus={len(missing_profiles)}")
        for line in missing_profiles:
            print(f"  missing {line}")
    else:
        print("sources_missing_org_focus=0")

    sector_ok = n == 0 or (with_sector / n) >= 0.85
    thematic_ok = n == 0 or (with_thematic / n) >= 0.95
    print(
        "gate_coverage="
        + ("PASS" if sector_ok and thematic_ok and not missing_profiles else "REVIEW")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
