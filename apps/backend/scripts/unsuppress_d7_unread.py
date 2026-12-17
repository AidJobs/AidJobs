r"""Dry-run / apply recovery for D-7 unread suppress after the successful-read fix.

Clears system suppress (``D-7 unread source``) only for sources that already have
a successful read in the last N days (ok/warn with admitted or observed rows).
Does not touch admin suppress, expiry, or other deletion reasons.

Default is read-only via AIDJOBS_READONLY_DB_URL. ``--apply`` requires aidjobs_app
and a separate owner approval (pg_dump of jobs first).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.d7 import (  # noqa: E402
    SUCCESSFUL_READ_CRAWL,
    UNREAD_SOURCE_DAYS,
    UNREAD_SUPPRESS_REASON,
    UNSUPPRESS_SOURCE_SQL,
)

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "AIDJOBS_DB_URL", "AIDJOBS_APP_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

ELIGIBLE_SOURCES_SQL = f"""
    SELECT s.id::text AS id,
           COALESCE(s.org_name, '(unknown)') AS org_name,
           COUNT(j.id) AS hidden_jobs
    FROM sources s
    JOIN jobs j ON j.source_id = s.id
    WHERE j.deleted_by = 'system'
      AND j.deletion_reason = '{UNREAD_SUPPRESS_REASON}'
      AND j.deleted_at IS NOT NULL
      AND EXISTS (
            SELECT 1 FROM crawl_logs c
            WHERE c.source_id = s.id
              AND {SUCCESSFUL_READ_CRAWL}
              AND c.ran_at >= NOW() - INTERVAL '{UNREAD_SOURCE_DAYS} days'
          )
    GROUP BY s.id, s.org_name
    ORDER BY hidden_jobs DESC, org_name
"""


def _one(cursor, sql: str, params=None) -> Any:
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply D-7 unread unsuppress recovery.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Clear suppress using aidjobs_app (default is read-only dry-run).",
    )
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    connect = psycopg2.connect if connect is None else connect

    if args.apply:
        url = _resolve_apply_url(environ)
        if not url:
            out("DATABASE_URL, AIDJOBS_DB_URL, or AIDJOBS_APP_DB_URL is not set")
            return 2
        app_name = "aidjobs-d7-unsuppress-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-d7-unsuppress-dryrun"

    try:
        conn = connect(url, connect_timeout=15, application_name=app_name)
    except Exception as exc:
        out(f"could not connect ({type(exc).__name__})")
        return 1

    try:
        if not args.apply:
            conn.set_session(readonly=True)
        with conn.cursor() as cur:
            read_only = _one(cur, "SHOW transaction_read_only")
            role = _one(cur, "SELECT current_user")
            out(f"mode: {'apply' if args.apply else 'dry-run'}")
            out(f"transaction_read_only: {read_only}")
            out(f"role: {role}")
            if not args.apply:
                if read_only != "on":
                    out("refused: the session is not read-only")
                    return 1
                if role != READONLY_ROLE:
                    out(f"refused: signed in as {role}, not {READONLY_ROLE}")
                    return 1
            else:
                if role != APPLY_ROLE:
                    out(f"refused: apply requires {APPLY_ROLE}, not {role}")
                    return 1
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(ELIGIBLE_SOURCES_SQL)
            rows = cur.fetchall()
            total_jobs = sum(int(r[2] or 0) for r in rows)
            out(f"eligible sources: {len(rows)}")
            out(f"hidden jobs that would clear: {total_jobs}")
            for source_id, org_name, hidden in rows[:25]:
                out(f"  {hidden}\t{org_name}\t{source_id}")
            if args.apply:
                cleared = 0
                for source_id, _org, _hidden in rows:
                    cur.execute(UNSUPPRESS_SOURCE_SQL, {"source_id": source_id})
                    cleared += len(cur.fetchall())
                conn.commit()
                out(f"cleared suppress on jobs: {cleared}")
            else:
                conn.rollback()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        out(f"unsuppress failed ({type(exc).__name__})")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
