r"""Dry-run and one-time backfill for T2-09 ``jobs.work_modality``.

Uses ``classify_work_modality`` (same rules as persist). Updates ``work_modality``
and may OR-set ``is_remote`` True when kinds are found; never clears ``is_remote``.

Default mode (``--dry-run``) is strictly read-only: AIDJOBS_READONLY_DB_URL,
transaction_read_only = on, current_user = aidjobs_readonly.

**Do not run ``--apply`` without separate owner approval and a verified jobs dump.**

Run dry-run from the repository root::

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\backfill_work_modality.py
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

from contracts.remote_modality import (  # noqa: E402
    classify_work_modality,
    text_says_remote_modality,
)

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "AIDJOBS_DB_URL")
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
           COALESCE(j.is_remote, FALSE) AS is_remote,
           j.work_modality
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
    ORDER BY org_name, j.id
"""

UPDATE_JOB_SQL = """
    UPDATE jobs
       SET work_modality = %(work_modality)s,
           is_remote = CASE
                         WHEN %(set_remote)s THEN TRUE
                         ELSE is_remote
                       END,
           updated_at = NOW()
     WHERE id = %(id)s
       AND status = 'active'
       AND deleted_at IS NULL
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
    """Propose work_modality (and optional is_remote OR-true) from the classifier."""
    parts = _location_parts(row)
    body = row.get("description") or row.get("description_snippet")
    modality = classify_work_modality(
        row.get("title"),
        body,
        location=row.get("location_raw"),
        places=parts,
    )
    set_remote = False
    if not bool(row.get("is_remote")) and text_says_remote_modality(
        row.get("title"),
        *parts,
        row.get("description"),
        row.get("description_snippet"),
    ):
        set_remote = True
    old = row.get("work_modality")
    if old == modality and not set_remote:
        return None
    return {
        "id": row["id"],
        "org_name": row["org_name"],
        "title": (row.get("title") or "")[:120],
        "old_modality": old,
        "work_modality": modality,
        "set_remote": set_remote,
        "reason": "classify_work_modality",
    }


def evaluate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    changes: list[dict[str, Any]] = []
    tally: Counter = Counter()
    for row in rows:
        change = compute_change(row)
        if change is not None:
            changes.append(change)
            tally[change["work_modality"]] += 1
            if change["set_remote"]:
                tally["also_set_is_remote"] += 1
    tally["would_update"] = len(changes)
    tally["active"] = len(rows)
    return changes, tally


def fetch_active_rows(cursor) -> list[dict[str, Any]]:
    cursor.execute(ACTIVE_JOBS_SQL)
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, rec)) for rec in cursor.fetchall()]


def print_report(changes: list[dict[str, Any]], tally: Counter, out) -> None:
    out(f"active non-deleted jobs: {tally['active']}")
    out(f"rows that would update: {tally['would_update']}")
    for label in ("remote", "hybrid", "onsite", "unknown"):
        if tally.get(label):
            out(f"  → {label}: {tally[label]}")
    if tally.get("also_set_is_remote"):
        out(f"  also OR-set is_remote: {tally['also_set_is_remote']}")
    if changes:
        out("")
        out("sample (up to 25):")
        for change in changes[:25]:
            out(
                f"  {change['org_name']}: {change['title']!r} "
                f"{change['old_modality']!r} → {change['work_modality']!r}"
            )


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply AidJobs work_modality backfill (T2-09).",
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
            out("DATABASE_URL or AIDJOBS_DB_URL is not set")
            return 2
        app_name = "aidjobs-work-modality-backfill-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-work-modality-backfill-dryrun"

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
                    cur.execute(
                        UPDATE_JOB_SQL,
                        {
                            "id": change["id"],
                            "work_modality": change["work_modality"],
                            "set_remote": change["set_remote"],
                        },
                    )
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
