r"""Dry-run and one-time backfill: Workday Apply URLs missing the board site slug.

Live Nature/WRI rows were stored as ``https://{host}/job/...``. Visitors need
``https://{host}/{site}/job/...`` (site from the source board URL via
``workday_board``). Also rewrites ``canonical_hash`` so the next crawl matches
(identity includes apply_url; leaving the old hash would create duplicates).

Default mode (``--dry-run``) is strictly read-only: ``AIDJOBS_READONLY_DB_URL``,
``transaction_read_only = on``, ``current_user = aidjobs_readonly``.

Run dry-run from the repository root::

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe `
        apps\backend\scripts\backfill_workday_apply_urls.py

Optional ``--apply`` updates ``apply_url``, ``canonical_hash``, and
``updated_at`` on matching non-deleted jobs, requiring ``current_user =
aidjobs_app``. When ``apply_url`` actually changes, ``last_checked_at`` and
``link_status`` (and ``last_confirmed_at``, once that column exists) are
cleared. Needs a separate user approval and a verified
``pg_dump`` of ``jobs`` before apply. Do not apply until Render Live includes
the reader fix.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import psycopg2
from psycopg2.extras import RealDictCursor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts import job_check_restore  # noqa: E402
from contracts.identity import both_keys, write_key  # noqa: E402
from crawler_v2.workday import _apply_url, workday_board  # noqa: E402

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("AIDJOBS_APP_DB_URL", "DATABASE_URL", "AIDJOBS_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

CANDIDATE_SQL = """
    SELECT
        j.id::text AS id,
        j.title,
        j.apply_url,
        j.canonical_hash,
        j.source_id::text AS source_id,
        COALESCE(s.org_name, j.org_name, '(unknown)') AS org_name,
        s.careers_url AS careers_url
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.deleted_at IS NULL
      AND j.apply_url IS NOT NULL
      AND j.apply_url <> ''
      AND j.apply_url ~* 'myworkdayjobs\\.com'
    ORDER BY org_name, j.title, j.id
"""

UPDATE_SQL = """
    UPDATE jobs
       SET apply_url = %(apply_url)s,
           canonical_hash = %(canonical_hash)s,
           updated_at = NOW(),
           last_checked_at = CASE WHEN apply_url IS DISTINCT FROM %(apply_url)s
                                  THEN NULL ELSE last_checked_at END,
           link_status = CASE WHEN apply_url IS DISTINCT FROM %(apply_url)s
                              THEN NULL ELSE link_status END
     WHERE id = %(id)s::uuid
       AND deleted_at IS NULL
       AND apply_url = %(old_apply_url)s
"""


def update_sql(cursor) -> str:
    """UPDATE_SQL, clearing the per-job confirmation too once its column exists."""
    if not job_check_restore.clears_confirmed_at(cursor):
        return UPDATE_SQL
    return UPDATE_SQL.replace(
        "ELSE link_status END",
        "ELSE link_status END,\n           "
        + job_check_restore.CLEAR_CONFIRMED_SQL.replace("%s", "%(apply_url)s"),
    )


def missing_site_shape(apply_url: str) -> bool:
    """True when the path's first segment is ``job`` (no board site slug)."""
    try:
        path = urlparse(apply_url).path or ""
    except ValueError:
        return False
    parts = [p for p in path.split("/") if p]
    return bool(parts) and parts[0].lower() == "job"


def reference_from_path(path: str) -> str | None:
    """Best-effort JR id from a Workday external path or Apply URL path."""
    segments = [p for p in (path or "").split("/") if p]
    if not segments:
        return None
    # Paths like Title_JR104429 or Title_2026-JR100590
    found = re.search(r"(JR\d+)", segments[-1], re.I)
    return found.group(1) if found else None


def plan_row(row: dict[str, Any]) -> dict[str, Any] | None:
    """Propose a rewrite, or None when the row is already correct / not eligible."""
    old_url = (row.get("apply_url") or "").strip()
    if not old_url or not missing_site_shape(old_url):
        return None
    careers = (row.get("careers_url") or "").strip()
    parsed = workday_board(careers) if careers else None
    if not parsed:
        return {
            "id": row["id"],
            "org_name": row.get("org_name") or "",
            "title": (row.get("title") or "")[:120],
            "skip": "unrecognised_source_board",
            "old_apply_url": old_url,
        }
    host, _tenant, site = parsed
    try:
        old_parts = urlparse(old_url)
    except ValueError:
        return {
            "id": row["id"],
            "org_name": row.get("org_name") or "",
            "title": (row.get("title") or "")[:120],
            "skip": "bad_apply_url",
            "old_apply_url": old_url,
        }
    if (old_parts.hostname or "").rstrip(".").lower() != host.lower():
        return {
            "id": row["id"],
            "org_name": row.get("org_name") or "",
            "title": (row.get("title") or "")[:120],
            "skip": "host_mismatch_source",
            "old_apply_url": old_url,
        }
    external_path = old_parts.path or ""
    new_url = _apply_url(host, site, external_path)
    if not new_url or new_url == old_url:
        return {
            "id": row["id"],
            "org_name": row.get("org_name") or "",
            "title": (row.get("title") or "")[:120],
            "skip": "rewrite_failed",
            "old_apply_url": old_url,
        }
    title = row.get("title") or ""
    ref = reference_from_path(external_path)
    if ref:
        new_hash = write_key(title, new_url, ref, heuristics=True)
        # Guard: next crawl with the same ref must still match this hash.
        if new_hash not in both_keys(title, new_url, ref):
            new_hash = write_key(title, new_url, heuristics=False)
    else:
        new_hash = write_key(title, new_url, heuristics=False)
    return {
        "id": row["id"],
        "org_name": row.get("org_name") or "",
        "title": title[:120],
        "old_apply_url": old_url,
        "apply_url": new_url,
        "old_canonical_hash": row.get("canonical_hash") or "",
        "canonical_hash": new_hash,
        "site": site,
        "skip": None,
    }


def evaluate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Counter]:
    changes: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    tally: Counter = Counter()
    tally["scanned_workday_host"] = len(rows)
    already_ok = 0
    for row in rows:
        if not missing_site_shape(row.get("apply_url") or ""):
            already_ok += 1
            continue
        plan = plan_row(row)
        if plan is None:
            already_ok += 1
            continue
        if plan.get("skip"):
            skipped.append(plan)
            tally[f"skip_{plan['skip']}"] += 1
            continue
        changes.append(plan)
        tally[f"site_{plan['site']}"] += 1
    tally["already_ok_shape"] = already_ok
    tally["would_rewrite"] = len(changes)
    tally["skipped"] = len(skipped)
    return changes, skipped, tally


def print_report(
    changes: list[dict[str, Any]],
    skipped: list[dict[str, Any]],
    tally: Counter,
    out,
) -> None:
    out(f"myworkdayjobs.com rows scanned: {tally['scanned_workday_host']}")
    out(f"already have site slug: {tally['already_ok_shape']}")
    out(f"would rewrite: {tally['would_rewrite']}")
    out(f"skipped: {tally['skipped']}")
    for key, count in sorted(tally.items()):
        if key.startswith("site_") or key.startswith("skip_"):
            out(f"  {key}: {count}")
    if changes:
        out("")
        out("rewrites (all):")
        for change in changes:
            out(
                f"  {change['org_name']}: {change['title']!r}\n"
                f"    old: {change['old_apply_url']}\n"
                f"    new: {change['apply_url']}"
            )
    if skipped:
        out("")
        out("skipped (all):")
        for item in skipped:
            out(
                f"  {item['skip']}: {item['org_name']}: {item['title']!r}\n"
                f"    url: {item['old_apply_url']}"
            )


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    row = cursor.fetchone()
    if isinstance(row, dict):
        return next(iter(row.values()))
    return row[0]


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply Workday Apply URL site-slug backfill.",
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
        app_name = "aidjobs-workday-apply-url-backfill-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-workday-apply-url-backfill-dryrun"

    try:
        conn = connect(url, connect_timeout=10, application_name=app_name)
    except Exception as exc:
        out(f"could not connect ({type(exc).__name__})")
        return 1

    try:
        if not args.apply:
            conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            read_only = _one(cur, "SHOW transaction_read_only")
            role = _one(cur, "SELECT current_user")
            out(f"mode: {'apply' if args.apply else 'dry-run'}")
            out(f"transaction_read_only: {read_only}")
            out(f"role: {role}")
            if not args.apply:
                if str(read_only).lower() != "on":
                    out("refused: the session is not read-only")
                    return 1
                if role != READONLY_ROLE:
                    out(f"refused: signed in as {role}, not {READONLY_ROLE}")
                    return 1
            else:
                if role != APPLY_ROLE:
                    out(f"refused: apply requires {APPLY_ROLE}, not {role}")
                    return 1
            cur.execute("SET LOCAL statement_timeout = '120s'")
            cur.execute(CANDIDATE_SQL)
            rows = [dict(r) for r in cur.fetchall()]
            changes, skipped, tally = evaluate_rows(rows)
            print_report(changes, skipped, tally, out)
            if args.apply:
                applied = 0
                statement = update_sql(cur) if changes else UPDATE_SQL
                for change in changes:
                    cur.execute(
                        statement,
                        {
                            "id": change["id"],
                            "apply_url": change["apply_url"],
                            "canonical_hash": change["canonical_hash"],
                            "old_apply_url": change["old_apply_url"],
                        },
                    )
                    applied += cur.rowcount
                conn.commit()
                out(f"applied updates: {applied}")
            else:
                conn.rollback()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        out(f"backfill failed ({type(exc).__name__}: {exc})")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
