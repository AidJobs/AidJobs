"""Backfill or shorten job deadlines from stored job descriptions.

Defaults to --dry-run (no database writes). Pass --apply explicitly to update
active non-deleted rows in a single transaction.

Modes:
- blank (default): fill rows whose deadline IS NULL from a labeled description date.
- --shorten: only shorten an existing deadline when the description's labeled date
  is earlier (applicant-safer). Never lengthens a deadline.

Safety invariants:
- Blank mode never overwrites an existing deadline (WHERE deadline IS NULL).
- Shorten mode only updates when the stored deadline is strictly later than the
  extracted day (WHERE deadline > %s::date).
- Never modifies job status (past extracted deadlines are naturally hidden by
  the public OPEN_JOBS_SQL filter without mutating status).
- Idempotent: re-running after --apply finds 0 matching rows to update.
- Refuses --apply on a read-only database session.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from typing import Any, Dict, List, Optional, Sequence

import psycopg2
from psycopg2.extras import RealDictCursor

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from contracts.deadline_text import (  # noqa: E402
    extract_deadline_match_from_text,
    structured_deadline_iso,
)

BATCH_SIZE = 35


def plan_backfill_updates(
    rows: Sequence[Dict[str, Any]],
    *,
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Pure planner: return candidate updates from active blank-deadline rows."""
    ref_today = today or date.today()
    planned: List[Dict[str, Any]] = []
    for row in rows:
        desc = row.get("description") or ""
        if not desc.strip():
            continue
        posted_on = row.get("posted_on")
        posted_iso = (
            posted_on.isoformat()
            if isinstance(posted_on, date)
            else (str(posted_on)[:10] if posted_on else None)
        )
        match = extract_deadline_match_from_text(
            desc, today=ref_today, posted_on=posted_iso
        )
        if match is None:
            continue
        iso_date, snippet, tier = match
        planned.append(
            {
                "id": str(row["id"]),
                "source": str(row.get("source_name") or row.get("org_name") or "unknown"),
                "title": str(row.get("title") or ""),
                "posted_on": posted_iso,
                "deadline": iso_date,
                "previous_deadline": None,
                "upcoming": iso_date >= ref_today.isoformat(),
                "tier": tier,
                "snippet": snippet,
            }
        )
    return planned


def plan_shorten_updates(
    rows: Sequence[Dict[str, Any]],
    *,
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Pure planner: shorten only when description label is earlier than stored day."""
    ref_today = today or date.today()
    planned: List[Dict[str, Any]] = []
    for row in rows:
        desc = row.get("description") or ""
        if not desc.strip():
            continue
        existing_iso = structured_deadline_iso(row.get("deadline"))
        if existing_iso is None:
            continue
        posted_on = row.get("posted_on")
        posted_iso = (
            posted_on.isoformat()
            if isinstance(posted_on, date)
            else (str(posted_on)[:10] if posted_on else None)
        )
        match = extract_deadline_match_from_text(
            desc, today=ref_today, posted_on=posted_iso
        )
        if match is None:
            continue
        iso_date, snippet, tier = match
        if iso_date >= existing_iso:
            continue
        planned.append(
            {
                "id": str(row["id"]),
                "source": str(row.get("source_name") or row.get("org_name") or "unknown"),
                "title": str(row.get("title") or ""),
                "posted_on": posted_iso,
                "deadline": iso_date,
                "previous_deadline": existing_iso,
                "upcoming": iso_date >= ref_today.isoformat(),
                "tier": tier,
                "snippet": snippet,
            }
        )
    return planned


def apply_backfill_updates(conn, updates: Sequence[Dict[str, Any]]) -> int:
    """Apply planned blank-deadline fills in one transaction; return rows updated."""
    if not updates:
        return 0
    updated_count = 0
    with conn:
        with conn.cursor() as cur:
            for item in updates:
                cur.execute(
                    """
                    UPDATE jobs
                    SET deadline = %s::date,
                        updated_at = NOW()
                    WHERE id = %s::uuid
                      AND status = 'active'
                      AND deleted_at IS NULL
                      AND deadline IS NULL
                    """,
                    (item["deadline"], item["id"]),
                )
                updated_count += cur.rowcount
    return updated_count


def apply_shorten_updates(conn, updates: Sequence[Dict[str, Any]]) -> int:
    """Apply planned deadline shortenings in one transaction; return rows updated."""
    if not updates:
        return 0
    updated_count = 0
    with conn:
        with conn.cursor() as cur:
            for item in updates:
                cur.execute(
                    """
                    UPDATE jobs
                    SET deadline = %s::date,
                        updated_at = NOW()
                    WHERE id = %s::uuid
                      AND status = 'active'
                      AND deleted_at IS NULL
                      AND deadline IS NOT NULL
                      AND deadline > %s::date
                    """,
                    (item["deadline"], item["id"], item["deadline"]),
                )
                updated_count += cur.rowcount
    return updated_count


def _get_db_url(*, apply: bool) -> str:
    if apply:
        url = os.environ.get("SUPABASE_DB_URL") or os.environ.get("DATABASE_URL") or ""
        if not url:
            raise RuntimeError(
                "Write DB URL not set (SUPABASE_DB_URL / DATABASE_URL) for --apply."
            )
        return url
    url = (
        os.environ.get("AIDJOBS_READONLY_DB_URL")
        or os.environ.get("SUPABASE_DB_URL")
        or os.environ.get("DATABASE_URL")
        or ""
    )
    if not url:
        raise RuntimeError(
            "Database URL not set (AIDJOBS_READONLY_DB_URL / SUPABASE_DB_URL / DATABASE_URL)."
        )
    return url


def _attach_descriptions(conn, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_id = {r["id"]: r for r in rows}
    ids = [r["id"] for r in rows]
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        for start in range(0, len(ids), BATCH_SIZE):
            chunk = ids[start : start + BATCH_SIZE]
            cur.execute(
                """
                SELECT id::text AS id, description
                FROM jobs
                WHERE id = ANY(%s::uuid[])
                """,
                (chunk,),
            )
            for desc_row in cur.fetchall():
                row = by_id.get(desc_row["id"])
                if row is not None:
                    row["description"] = desc_row.get("description") or ""
    return rows


def _fetch_blank_rows(conn) -> List[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT
                j.id::text AS id,
                j.title,
                j.org_name,
                j.posted_on,
                COALESCE(s.org_name, j.org_name, 'unknown') AS source_name
            FROM jobs j
            LEFT JOIN sources s ON s.id = j.source_id
            WHERE j.status = 'active'
              AND j.deleted_at IS NULL
              AND j.deadline IS NULL
            ORDER BY source_name, j.title, j.id
            """
        )
        rows = [dict(r) for r in cur.fetchall()]
    return _attach_descriptions(conn, rows)


def _fetch_dated_rows(conn) -> List[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT
                j.id::text AS id,
                j.title,
                j.org_name,
                j.posted_on,
                j.deadline,
                COALESCE(s.org_name, j.org_name, 'unknown') AS source_name
            FROM jobs j
            LEFT JOIN sources s ON s.id = j.source_id
            WHERE j.status = 'active'
              AND j.deleted_at IS NULL
              AND j.deadline IS NOT NULL
            ORDER BY source_name, j.title, j.id
            """
        )
        rows = [dict(r) for r in cur.fetchall()]
    return _attach_descriptions(conn, rows)


def _safe_ascii(text: str, limit: int = 90) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 3] + "..."
    return cleaned.encode("ascii", errors="replace").decode("ascii")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill missing job deadlines from descriptions, or shorten mismatches "
            "(dry-run by default)."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write deadline updates to jobs.deadline (default is dry-run).",
    )
    parser.add_argument(
        "--shorten",
        action="store_true",
        help=(
            "Shorten existing deadlines when description label is earlier "
            "(default mode fills blank deadlines only)."
        ),
    )
    parser.add_argument(
        "--today",
        default=None,
        help="Override reference date (YYYY-MM-DD).",
    )
    args = parser.parse_args(argv)
    ref_today = date.fromisoformat(args.today) if args.today else date.today()

    conn = psycopg2.connect(_get_db_url(apply=args.apply))
    try:
        if not args.apply:
            conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_read_only;")
            ro = str(cur.fetchone()[0]).lower()
            cur.execute("SELECT current_user;")
            user = str(cur.fetchone()[0])

        if args.apply and ro == "on":
            raise RuntimeError(
                f"Refusing --apply: DB session for user {user} is read-only."
            )

        if args.shorten:
            rows = _fetch_dated_rows(conn)
            if args.apply:
                conn.rollback()
            updates = plan_shorten_updates(rows, today=ref_today)
            mode_label = "SHORTEN"
        else:
            rows = _fetch_blank_rows(conn)
            if args.apply:
                conn.rollback()
            updates = plan_backfill_updates(rows, today=ref_today)
            mode_label = "BLANK-FILL"

        upcoming = sum(1 for u in updates if u["upcoming"])
        past = len(updates) - upcoming

        mode = "APPLY" if args.apply else "DRY-RUN"
        print(f"=== Deadline Backfill ({mode}, {mode_label}, {ref_today.isoformat()}) ===")
        print(f"DB user: {user} | active rows scanned: {len(rows)}")
        print(
            f"Planned updates: {len(updates)} "
            f"(upcoming: {upcoming}, past: {past})"
        )
        for u in updates:
            tag = "UPCOMING" if u["upcoming"] else "PAST    "
            prev = u.get("previous_deadline")
            change = f"{prev}->{u['deadline']}" if prev else u["deadline"]
            print(
                f"[{tag}] {change} | {_safe_ascii(u['source'], 20):<20} | "
                f"{u['id'][:8]} | {_safe_ascii(u['title'], 40):<40} | {u['tier']}"
            )

        if not args.apply:
            print(
                "Dry-run complete. Re-run with --apply to write these deadlines"
                + (" (shorten mode)." if args.shorten else ".")
            )
            return 0

        if args.shorten:
            updated = apply_shorten_updates(conn, updates)
        else:
            updated = apply_backfill_updates(conn, updates)
        print(f"Applied {updated} deadline updates in one transaction.")
        print(
            "Next: refresh the title-facts cache (restart/rebuild) and reindex search if needed."
        )
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
