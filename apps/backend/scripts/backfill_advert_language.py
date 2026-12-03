r"""Dry-run and one-time backfill for Package B2 advert language.

Uses the same central detector as persist (`contracts.advert_language`): stored
code when mapped, else title + enough of the job description. Always proposes
a canonical ISO-ish code (never null).

Default mode (`--dry-run`) is strictly read-only: AIDJOBS_READONLY_DB_URL,
transaction_read_only = on, current_user = aidjobs_readonly.

Run dry-run from the repository root:

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\backfill_advert_language.py

Optional `--apply` updates ONLY advert_language and updated_at on active,
non-deleted jobs, requiring current_user = aidjobs_app (never postgres). Needs
a separate user approval and a verified pg_dump of jobs before apply.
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

from contracts.advert_language import (  # noqa: E402
    detect_advert_language,
    language_to_code,
    map_advert_language,
)

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "SUPABASE_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

ACTIVE_JOBS_SQL = """
    SELECT j.id,
           COALESCE(s.org_name, j.org_name, '(unknown)') AS org_name,
           j.title,
           j.description,
           j.description_snippet,
           j.advert_language
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
    ORDER BY org_name, j.id
"""

UPDATE_JOB_SQL = """
    UPDATE jobs
       SET advert_language = %(advert_language)s,
           updated_at = NOW()
     WHERE id = %(id)s
       AND status = 'active'
       AND deleted_at IS NULL
       AND advert_language IS DISTINCT FROM %(advert_language)s
"""


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def compute_change(row: dict[str, Any]) -> dict[str, Any] | None:
    """Propose a new advert_language code when it differs from stored."""
    language = detect_advert_language(
        row.get("title"),
        row.get("description") or row.get("description_snippet"),
        stored=row.get("advert_language"),
    )
    new_code = language_to_code(language)
    old_raw = row.get("advert_language")
    old_mapped = map_advert_language(old_raw)
    old_code = language_to_code(old_mapped) if old_mapped else None
    # Normalise existing allowlisted codes so "en" / "English" compare equal.
    if old_code == new_code:
        return None
    if old_raw is not None and str(old_raw).strip().lower() == new_code:
        return None
    return {
        "id": row["id"],
        "org_name": row["org_name"],
        "title": (row.get("title") or "")[:120],
        "old": old_raw,
        "advert_language": new_code,
        "label": language,
    }


def evaluate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    changes: list[dict[str, Any]] = []
    tally: Counter = Counter()
    for row in rows:
        change = compute_change(row)
        if change is not None:
            changes.append(change)
            tally[f"to_{change['advert_language']}"] += 1
        else:
            mapped = map_advert_language(row.get("advert_language"))
            if mapped is None:
                # Detector kept ambient English without a stored code change path
                # only when already en — count as already.
                lang = detect_advert_language(
                    row.get("title"),
                    row.get("description") or row.get("description_snippet"),
                    stored=row.get("advert_language"),
                )
                tally[f"already_{language_to_code(lang)}"] += 1
            else:
                tally[f"already_{language_to_code(mapped)}"] += 1
    tally["would_change"] = len(changes)
    tally["active"] = len(rows)
    return changes, tally


def fetch_active_rows(cursor) -> list[dict[str, Any]]:
    cursor.execute(ACTIVE_JOBS_SQL)
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, rec)) for rec in cursor.fetchall()]


def print_report(changes: list[dict[str, Any]], tally: Counter, out) -> None:
    out(f"active non-deleted jobs: {tally['active']}")
    out(f"rows that would change advert_language: {tally['would_change']}")
    for key, count in sorted(tally.items()):
        if key in ("active", "would_change"):
            continue
        out(f"  {key}: {count}")
    if changes:
        out("")
        out("sample (up to 25):")
        for change in changes[:25]:
            out(
                f"  {change['org_name']}: {change['title']!r} "
                f"{change['old']!r} -> {change['advert_language']} ({change['label']})"
            )


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply AidJobs advert-language backfill.",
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
        app_name = "aidjobs-advert-language-backfill-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-advert-language-backfill-dryrun"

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
                            "advert_language": change["advert_language"],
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
