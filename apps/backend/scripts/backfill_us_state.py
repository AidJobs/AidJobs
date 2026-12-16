r"""Dry-run and one-time backfill for T2-04 us_state / us_state_basis.

Uses the same ``read_us_state`` as crawl writers. Updates ONLY those two columns
and ``updated_at`` where the pair differs. Never touches country, city, status,
or search.

Default mode is read-only: AIDJOBS_READONLY_DB_URL, transaction_read_only=on,
role aidjobs_readonly.

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\backfill_us_state.py

``--apply`` requires aidjobs_app (never postgres), a separate owner approval, and
a verified pg_dump of jobs first.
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

from contracts.countries import read_us_state  # noqa: E402

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "AIDJOBS_DB_URL", "AIDJOBS_APP_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

SELECT_SQL = f"""
    SELECT j.id,
           j.country_iso,
           j.location_raw,
           j.locations,
           j.us_state,
           j.us_state_basis
    FROM jobs j
    WHERE j.deleted_at IS NULL
    ORDER BY j.id
"""

UPDATE_SQL = """
    UPDATE jobs
       SET us_state = %(us_state)s,
           us_state_basis = %(us_state_basis)s,
           updated_at = NOW()
     WHERE id = %(id)s
       AND deleted_at IS NULL
"""


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def _locations(value) -> list:
    if isinstance(value, (list, tuple)):
        return [item for item in value if isinstance(item, str) and item.strip()]
    return []


def _multi(location: str, locations) -> bool:
    if len(_locations(locations)) > 1:
        return True
    return any(sep in (location or "") for sep in ";/|")


def compute_change(row: dict[str, Any]) -> dict[str, Any] | None:
    location = row.get("location_raw") if isinstance(row.get("location_raw"), str) else ""
    code, basis = read_us_state(
        row.get("country_iso"),
        location,
        multi_location=_multi(location, row.get("locations")),
    )
    old_code = row.get("us_state")
    old_basis = row.get("us_state_basis")
    if old_code == code and old_basis == basis:
        return None
    return {
        "id": row["id"],
        "old_us_state": old_code,
        "old_us_state_basis": old_basis,
        "us_state": code,
        "us_state_basis": basis,
    }


def evaluate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    changes: list[dict[str, Any]] = []
    tally: Counter = Counter()
    for row in rows:
        change = compute_change(row)
        if change is None:
            tally["unchanged"] += 1
            continue
        changes.append(change)
        if change["us_state"] and not change["old_us_state"]:
            tally["fill"] += 1
        elif change["old_us_state"] and not change["us_state"]:
            tally["clear"] += 1
        elif change["us_state"] != change["old_us_state"]:
            tally["recode"] += 1
        else:
            tally["basis_only"] += 1
    tally["scanned"] = len(rows)
    tally["would_change"] = len(changes)
    return changes, tally


def fetch_rows(cursor) -> list[dict[str, Any]]:
    cursor.execute(SELECT_SQL)
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, rec)) for rec in cursor.fetchall()]


def print_report(changes: list[dict[str, Any]], tally: Counter, out, *, samples: int) -> None:
    out(f"scanned non-deleted jobs: {tally['scanned']}")
    out(f"would_change: {tally['would_change']}")
    for key in ("unchanged", "fill", "clear", "recode", "basis_only"):
        if tally.get(key):
            out(f"  {key}: {tally[key]}")
    if changes and samples > 0:
        out("")
        out(f"sample (up to {samples}):")
        for change in changes[:samples]:
            out(
                f"  {change['id']}: "
                f"{change['old_us_state']!r}/{change['old_us_state_basis']!r}"
                f" -> {change['us_state']!r}/{change['us_state_basis']!r}"
            )


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply AidJobs us_state backfill (T2-04).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write updates using aidjobs_app (default is read-only dry-run).",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=15,
        help="How many change samples to print",
    )
    args = parser.parse_args(argv)
    if args.samples < 0:
        out("samples must be >= 0")
        return 2
    environ = os.environ if environ is None else environ
    connect = psycopg2.connect if connect is None else connect

    if args.apply:
        url = _resolve_apply_url(environ)
        if not url:
            out("DATABASE_URL, AIDJOBS_DB_URL, or AIDJOBS_APP_DB_URL is not set")
            return 2
        app_name = "aidjobs-us-state-backfill-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-us-state-backfill-dryrun"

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
            cur.execute("SET LOCAL statement_timeout = '120s'")
            rows = fetch_rows(cur)
            changes, tally = evaluate_rows(rows)
            print_report(changes, tally, out, samples=args.samples)
            if args.apply:
                for change in changes:
                    cur.execute(
                        UPDATE_SQL,
                        {
                            "id": change["id"],
                            "us_state": change["us_state"],
                            "us_state_basis": change["us_state_basis"],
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
