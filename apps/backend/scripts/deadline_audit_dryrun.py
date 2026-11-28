"""Read-only audit of deadline extraction and rolling detection on live active jobs.

Connects in read-only mode (intended to run via scripts/with-readonly-db.ps1 using
aidjobs_readonly), scans every active non-deleted job with deadline IS NULL in small
ID batches (staying well under aidjobs_readonly's 15s statement_timeout), and prints
an accuracy report of:
- Per-source counts (upcoming extracted, past extracted, rolling, remaining blank)
- Every extracted deadline with rule name and matched line snippet
- Any candidates dropped solely by the posted_on guard (for diagnostic review)
- Every rolling/open-until-filled detection with matched snippet

Read-only: never writes to the database.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Sequence

import psycopg2
from psycopg2.extras import RealDictCursor

# Ensure apps/backend is importable when invoked as a script.
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from contracts.deadline_text import (  # noqa: E402
    extract_deadline_match_from_text,
    rolling_match_snippet,
)

BATCH_SIZE = 35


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
        raise RuntimeError(f"Expected read-only session, got transaction_read_only={ro}")
    return conn, str(user)


def _fetch_blank_deadline_jobs(conn) -> List[Dict[str, Any]]:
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
        meta_rows = [dict(r) for r in cur.fetchall()]

    by_id: Dict[str, Dict[str, Any]] = {r["id"]: r for r in meta_rows}
    ids = [r["id"] for r in meta_rows]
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
    return meta_rows


def _safe_ascii(text: str, limit: int = 120) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 3] + "..."
    return cleaned.encode("ascii", errors="replace").decode("ascii")


def analyze_rows(
    rows: Sequence[Dict[str, Any]],
    *,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    ref_today = today or date.today()
    extracted: List[Dict[str, Any]] = []
    dropped_by_posted_on: List[Dict[str, Any]] = []
    rolling: List[Dict[str, Any]] = []
    per_source: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {
            "total": 0,
            "empty_desc": 0,
            "upcoming": 0,
            "past": 0,
            "rolling": 0,
            "still_blank": 0,
        }
    )

    for row in rows:
        source = str(row.get("source_name") or row.get("org_name") or "unknown")
        stats = per_source[source]
        stats["total"] += 1
        desc = row.get("description") or ""
        if not desc.strip():
            stats["empty_desc"] += 1
            stats["still_blank"] += 1
            continue

        posted_on = row.get("posted_on")
        posted_iso = posted_on.isoformat() if isinstance(posted_on, date) else (
            str(posted_on)[:10] if posted_on else None
        )
        match = extract_deadline_match_from_text(
            desc, today=ref_today, posted_on=posted_iso
        )
        if match is not None:
            iso_date, snippet, tier = match
            is_upcoming = iso_date >= ref_today.isoformat()
            stats["upcoming" if is_upcoming else "past"] += 1
            extracted.append(
                {
                    "id": row["id"],
                    "source": source,
                    "title": row.get("title") or "",
                    "posted_on": posted_iso,
                    "deadline": iso_date,
                    "upcoming": is_upcoming,
                    "tier": tier,
                    "snippet": snippet,
                }
            )
            continue

        # Diagnostic check: would it match without posted_on guard?
        if posted_iso:
            no_post_match = extract_deadline_match_from_text(
                desc, today=ref_today, posted_on=None
            )
            if no_post_match is not None:
                iso_date, snippet, tier = no_post_match
                dropped_by_posted_on.append(
                    {
                        "id": row["id"],
                        "source": source,
                        "title": row.get("title") or "",
                        "posted_on": posted_iso,
                        "deadline": iso_date,
                        "tier": tier,
                        "snippet": snippet,
                    }
                )

        rolling_snip = rolling_match_snippet(desc)
        if rolling_snip:
            stats["rolling"] += 1
            rolling.append(
                {
                    "id": row["id"],
                    "source": source,
                    "title": row.get("title") or "",
                    "posted_on": posted_iso,
                    "snippet": rolling_snip,
                }
            )
        else:
            stats["still_blank"] += 1

    return {
        "today": ref_today.isoformat(),
        "total_blank": len(rows),
        "per_source": dict(per_source),
        "extracted": extracted,
        "dropped_by_posted_on": dropped_by_posted_on,
        "rolling": rolling,
    }


def _print_report(report: Dict[str, Any], db_user: str) -> None:
    print(f"=== Deadline Quality Dry-Run Audit ({report['today']}) ===")
    print(f"DB user: {db_user} (transaction_read_only=on)")
    print(f"Active jobs with deadline IS NULL: {report['total_blank']}")
    extracted = report["extracted"]
    upcoming = [e for e in extracted if e["upcoming"]]
    past = [e for e in extracted if not e["upcoming"]]
    rolling = report["rolling"]
    dropped = report["dropped_by_posted_on"]
    print(
        f"Extracted deadlines: {len(extracted)} "
        f"(upcoming >= {report['today']}: {len(upcoming)}, past: {len(past)})"
    )
    print(f"Detected rolling (no fixed deadline): {len(rolling)}")
    print(f"Dropped solely by posted_on guard: {len(dropped)}")
    print()

    print("--- Per-source breakdown ---")
    header = (
        f"{'Source':<28} {'Blank':>5} {'NoDesc':>6} "
        f"{'Upcm':>5} {'Past':>5} {'Roll':>5} {'Left':>5}"
    )
    print(header)
    print("-" * len(header))
    for source, s in sorted(
        report["per_source"].items(), key=lambda kv: (-kv[1]["total"], kv[0])
    ):
        print(
            f"{_safe_ascii(source, 28):<28} "
            f"{s['total']:>5} {s['empty_desc']:>6} {s['upcoming']:>5} "
            f"{s['past']:>5} {s['rolling']:>5} {s['still_blank']:>5}"
        )
    print()

    print(f"--- All extracted deadlines ({len(extracted)}) ---")
    for e in extracted:
        tag = "UPCOMING" if e["upcoming"] else "PAST    "
        print(
            f"[{tag}] {e['deadline']} | posted={e['posted_on'] or '-':<10} | "
            f"{_safe_ascii(e['source'], 20):<20} | {e['id'][:8]} | "
            f"{_safe_ascii(e['title'], 40):<40} | {e['tier']:<13} | "
            f"{_safe_ascii(e['snippet'], 95)}"
        )
    print()

    if dropped:
        print(f"--- Dropped solely by posted_on guard ({len(dropped)}) ---")
        for d in dropped:
            print(
                f"[DROPPED] {d['deadline']} < posted={d['posted_on']} | "
                f"{_safe_ascii(d['source'], 20):<20} | {d['id'][:8]} | "
                f"{_safe_ascii(d['title'], 40):<40} | {d['tier']:<13} | "
                f"{_safe_ascii(d['snippet'], 95)}"
            )
        print()

    print(f"--- All rolling detections without fixed deadline ({len(rolling)}) ---")
    for r in rolling:
        print(
            f"[ROLLING ] {_safe_ascii(r['source'], 20):<20} | {r['id'][:8]} | "
            f"{_safe_ascii(r['title'], 45):<45} | {_safe_ascii(r['snippet'], 100)}"
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit of deadline extraction and rolling detection."
    )
    parser.add_argument(
        "--today",
        help="Override reference date (YYYY-MM-DD) for deterministic runs.",
        default=None,
    )
    args = parser.parse_args(argv)
    ref_today = date.fromisoformat(args.today) if args.today else date.today()

    conn, user = _connect_readonly()
    try:
        rows = _fetch_blank_deadline_jobs(conn)
    finally:
        conn.close()

    report = analyze_rows(rows, today=ref_today)
    _print_report(report, user)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
