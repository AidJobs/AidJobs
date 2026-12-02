r"""Dry-run and one-time backfill for Package R remote / home-based modality.

Uses the same central detector as persist (`contracts.remote_modality`): title +
location + full job description. Sets ``is_remote`` True only; never clears.

Default mode (`--dry-run`) is strictly read-only: AIDJOBS_READONLY_DB_URL,
transaction_read_only = on, current_user = aidjobs_readonly.

Run dry-run from the repository root:

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\backfill_remote_modality.py

Optional `--apply` updates ONLY is_remote and updated_at on active, non-deleted
jobs, requiring current_user = aidjobs_app (never postgres). Needs a separate
user approval and a verified pg_dump of jobs before apply.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.remote_modality import text_says_remote_modality  # noqa: E402

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "SUPABASE_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

ACTIVE_JOBS_SQL = """
    SELECT j.id,
           COALESCE(s.org_name, j.org_name, '(unknown)') AS org_name,
           j.title,
           j.location_raw,
           j.locations,
           j.description,
           j.description_snippet,
           COALESCE(j.is_remote, FALSE) AS is_remote
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
    ORDER BY org_name, j.id
"""

UPDATE_JOB_SQL = """
    UPDATE jobs
       SET is_remote = TRUE,
           updated_at = NOW()
     WHERE id = %(id)s
       AND status = 'active'
       AND deleted_at IS NULL
       AND COALESCE(is_remote, FALSE) IS NOT TRUE
"""


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def _location_parts(row: dict[str, Any]) -> list[Any]:
    parts: list[Any] = [row.get("location_raw")]
    locations = row.get("locations")
    if isinstance(locations, (list, tuple)):
        parts.extend(locations)
    elif isinstance(locations, str):
        parts.append(locations)
    return parts


def compute_change(row: dict[str, Any]) -> dict[str, Any] | None:
    """Propose setting is_remote True when the central detector finds evidence."""
    if bool(row.get("is_remote")):
        return None
    if not text_says_remote_modality(
        row.get("title"),
        *_location_parts(row),
        row.get("description"),
        row.get("description_snippet"),
    ):
        return None
    return {
        "id": row["id"],
        "org_name": row["org_name"],
        "title": (row.get("title") or "")[:120],
        "old_remote": False,
        "is_remote": True,
        "reason": "remote_from_jd",
    }


def evaluate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    changes: list[dict[str, Any]] = []
    tally: Counter = Counter()
    already = 0
    for row in rows:
        if bool(row.get("is_remote")):
            already += 1
        change = compute_change(row)
        if change is not None:
            changes.append(change)
            tally[change["reason"]] += 1
    tally["already_remote"] = already
    tally["would_set"] = len(changes)
    tally["active"] = len(rows)
    return changes, tally


def fetch_active_rows(cursor) -> list[dict[str, Any]]:
    cursor.execute(ACTIVE_JOBS_SQL)
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, rec)) for rec in cursor.fetchall()]


def print_report(changes: list[dict[str, Any]], tally: Counter, out) -> None:
    out(f"active non-deleted jobs: {tally['active']}")
    out(f"already is_remote: {tally['already_remote']}")
    out(f"rows that would set is_remote: {tally['would_set']}")
    for reason, count in sorted(tally.items()):
        if reason in ("active", "already_remote", "would_set"):
            continue
        out(f"  {reason}: {count}")
    if changes:
        out("")
        out("sample (up to 25):")
        for change in changes[:25]:
            out(f"  {change['org_name']}: {change['title']!r}")


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply AidJobs remote modality backfill.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write updates using aidjobs_app (default is read-only dry-run).",
    )
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    connect = psycopg2.connect if connect is None else connect

    if args.apply:
        url = _resolve_apply_url(environ)
        if not url:
            out("DATABASE_URL or SUPABASE_DB_URL is not set")
            return 2
        app_name = "aidjobs-remote-modality-backfill-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-remote-modality-backfill-dryrun"

    try:
        conn = connect(url, connect_timeout=10, application_name=app_name)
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
            rows = fetch_active_rows(cur)
            changes, tally = evaluate_rows(rows)
            print_report(changes, tally, out)
            if args.apply:
                for change in changes:
                    cur.execute(UPDATE_JOB_SQL, {"id": change["id"]})
                conn.commit()
                out(f"applied updates: {len(changes)}")
            else:
                conn.rollback()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        out(f"backfill failed ({type(exc).__name__})")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
