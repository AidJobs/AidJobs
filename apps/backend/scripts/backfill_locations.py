r"""Dry-run and one-time backfill for job country/remote placement.

Default mode (`--dry-run`) is strictly read-only: it connects via AIDJOBS_READONLY_DB_URL,
forces a read-only session, verifies transaction_read_only = on and current_user = aidjobs_readonly,
and reports every active job whose country, country_iso, or is_remote would change.

Run dry-run from the repository root:

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\backfill_locations.py

Optional `--apply` updates ONLY country, country_iso, is_remote, and updated_at on active,
non-deleted jobs in a single transaction, requiring current_user = aidjobs_app (never postgres).
It never touches location_raw or city and never prints connection strings or raw error text.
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

from contracts.countries import (  # noqa: E402
    classify_location_scope,
    countries_named,
    read_location,
    read_location_fallback,
)

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "SUPABASE_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

ACTIVE_JOBS_SQL = """
    SELECT j.id,
           COALESCE(s.org_name, j.org_name, '(unknown)') AS org_name,
           j.title,
           j.location_raw,
           j.description_snippet,
           j.country,
           j.country_iso,
           COALESCE(j.is_remote, FALSE) AS is_remote
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
    ORDER BY org_name, j.id
"""

UPDATE_JOB_SQL = """
    UPDATE jobs
       SET country = %(country)s,
           country_iso = %(country_iso)s,
           is_remote = %(is_remote)s,
           updated_at = NOW()
     WHERE id = %(id)s
       AND status = 'active'
       AND deleted_at IS NULL
"""


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def compute_change(row: dict[str, Any]) -> dict[str, Any] | None:
    """Compute the proposed (country, country_iso, is_remote) update for one active job row.

    Returns None when nothing changes. Preserves structured reader-supplied countries when
    location_raw names no country (e.g. an office/venue name) and never clears is_remote=True.
    Clears country/country_iso when location_raw explicitly names multiple distinct countries.
    """
    loc = row.get("location_raw")
    title = row.get("title")
    desc = row.get("description_snippet")
    old_country = row.get("country")
    old_iso = row.get("country_iso")
    old_remote = bool(row.get("is_remote"))

    new_country = old_country
    new_iso = old_iso
    new_remote = old_remote
    reason = ""

    if isinstance(loc, str) and loc.strip():
        reading = read_location(loc)
        if reading is not None:
            named = countries_named(loc)
            if reading["country_iso"]:
                new_country = reading["country"]
                new_iso = reading["country_iso"]
                if old_iso is None:
                    reason = "placed"
                elif old_iso != new_iso or old_country != new_country:
                    reason = "country_changed"
            elif len(named) >= 2 and old_iso is not None:
                new_country = None
                new_iso = None
                reason = "cleared_multi_country"
            if reading["is_remote"] and not old_remote:
                new_remote = True
                reason = reason or "remote_flag"
    elif old_iso is None:
        reading = read_location_fallback(title, desc)
        if reading is not None:
            if reading["country_iso"]:
                new_country = reading["country"]
                new_iso = reading["country_iso"]
                reason = "placed_from_fallback"
            if reading["is_remote"] and not old_remote:
                new_remote = True
                reason = reason or "remote_from_fallback"

    if (new_country, new_iso, new_remote) == (old_country, old_iso, old_remote):
        return None
    return {
        "id": row["id"],
        "org_name": row["org_name"],
        "title": title or "",
        "location_raw": loc,
        "old_country": old_country,
        "old_iso": old_iso,
        "old_remote": old_remote,
        "country": new_country,
        "country_iso": new_iso,
        "is_remote": new_remote,
        "reason": reason or "updated",
    }


def evaluate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    changes: list[dict[str, Any]] = []
    scopes: Counter = Counter()
    for row in rows:
        change = compute_change(row)
        final_iso = change["country_iso"] if change else row.get("country_iso")
        final_remote = change["is_remote"] if change else bool(row.get("is_remote"))
        scope = classify_location_scope(
            row.get("location_raw"),
            row.get("title"),
            is_remote=final_remote,
            country_iso=final_iso,
        )
        scopes[scope] += 1
        if change is not None:
            changes.append(change)
    return changes, scopes


def fetch_active_rows(cursor) -> list[dict[str, Any]]:
    cursor.execute(ACTIVE_JOBS_SQL)
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, rec)) for rec in cursor.fetchall()]


def print_report(rows: list[dict[str, Any]], changes: list[dict[str, Any]], scopes: Counter, out):
    by_reason = Counter(c["reason"] for c in changes)
    out(f"active non-deleted jobs: {len(rows)}")
    out(f"rows with changes: {len(changes)}")
    for reason, count in sorted(by_reason.items()):
        out(f"  {reason}: {count}")
    out("post-backfill location scopes:")
    for scope in ("country", "global_roster", "unlisted"):
        out(f"  {scope}: {scopes.get(scope, 0)}")

    grouped: Counter = Counter()
    for c in changes:
        key = (
            c["reason"],
            c["org_name"],
            c["location_raw"] or "(blank)",
            f"{c['old_iso'] or '-'} -> {c['country_iso'] or '-'}",
            f"remote:{c['old_remote']}->{c['is_remote']}",
        )
        grouped[key] += 1
    if grouped:
        out("")
        out("grouped changes:")
        for (reason, org, loc, iso_diff, rem_diff), count in sorted(grouped.items()):
            out(f"  [{reason}] {org} ({count}x) | {loc!r} | {iso_diff} | {rem_diff}")


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(description="Dry-run or apply AidJobs location backfill.")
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
        app_name = "aidjobs-location-backfill-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-location-backfill-dryrun"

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
            cur.execute("SET LOCAL statement_timeout = '20s'")
            rows = fetch_active_rows(cur)
            changes, scopes = evaluate_rows(rows)
            print_report(rows, changes, scopes, out)
            if args.apply:
                for change in changes:
                    cur.execute(
                        UPDATE_JOB_SQL,
                        {
                            "id": change["id"],
                            "country": change["country"],
                            "country_iso": change["country_iso"],
                            "is_remote": change["is_remote"],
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
