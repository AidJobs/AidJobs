"""Read-only stratified sample for the deterministic sector/SDG classifier.

Connects as aidjobs_readonly (via scripts/with-readonly-db.ps1), proves
transaction_read_only=on, samples about 65 active open jobs across sources, runs
classify_job locally, and prints a review sheet. Never writes to the database.

Labels are not stored: print the rows for human review against the gate
(domain precision >= 90%, SDG precision >= 92%, zero false SDGs on
non-programmatic roles). Coverage is reported, not gated.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List

import psycopg2
from psycopg2.extras import RealDictCursor

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from core.sector_classifier import classify_job  # noqa: E402

DEFAULT_PER_SOURCE = 4
DEFAULT_CAP = 65
EXPECTED_ROLE = "aidjobs_readonly"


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


def _fetch_open_jobs(conn) -> List[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT
                j.id::text AS id,
                j.title,
                j.org_name,
                COALESCE(s.org_name, j.org_name, 'unknown') AS source_name,
                CASE
                    WHEN j.description IS NULL OR length(btrim(j.description)) = 0
                    THEN false ELSE true
                END AS has_description
            FROM jobs j
            LEFT JOIN sources s ON s.id = j.source_id
            WHERE j.status = 'active'
              AND j.deleted_at IS NULL
              AND (j.deadline IS NULL OR j.deadline >= CURRENT_DATE)
            ORDER BY source_name, j.title, j.id
            """
        )
        meta = [dict(r) for r in cur.fetchall()]

    by_id = {r["id"]: r for r in meta}
    ids = [r["id"] for r in meta]
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        for start in range(0, len(ids), 40):
            chunk = ids[start : start + 40]
            cur.execute(
                """
                SELECT id::text AS id, left(description, 20000) AS description
                FROM jobs
                WHERE id = ANY(%s::uuid[])
                """,
                (chunk,),
            )
            for row in cur.fetchall():
                item = by_id.get(row["id"])
                if item is not None:
                    item["description"] = row.get("description") or ""
    return meta


def _stratified_sample(
    rows: List[Dict[str, Any]],
    *,
    per_source: int,
    cap: int,
) -> List[Dict[str, Any]]:
    by_source: dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_source[row["source_name"]].append(row)

    sample: List[Dict[str, Any]] = []
    # Prefer a mix of title-only and full-description within each source.
    for source in sorted(by_source):
        group = by_source[source]
        with_desc = [r for r in group if r.get("has_description")]
        title_only = [r for r in group if not r.get("has_description")]
        picked: List[Dict[str, Any]] = []
        for pool in (with_desc, title_only):
            for row in pool:
                if len(picked) >= per_source:
                    break
                picked.append(row)
            if len(picked) >= per_source:
                break
        sample.extend(picked)
        if len(sample) >= cap:
            break
    return sample[:cap]


def _safe(text: str, limit: int = 100) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 3] + "..."
    return cleaned.encode("ascii", errors="replace").decode("ascii")


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only sector/SDG classifier evaluation sample."
    )
    parser.add_argument("--per-source", type=int, default=DEFAULT_PER_SOURCE)
    parser.add_argument("--cap", type=int, default=DEFAULT_CAP)
    parser.add_argument(
        "--json-out",
        default="",
        help="Optional path to write the sample as JSON (local file only).",
    )
    args = parser.parse_args(argv)

    conn, user = _connect_readonly()
    try:
        rows = _fetch_open_jobs(conn)
        sample = _stratified_sample(
            rows, per_source=args.per_source, cap=args.cap
        )
        print(f"readonly_user={user} open_jobs={len(rows)} sample={len(sample)}")
        print(
            "Gate (human labels): domain precision >= 90%; "
            "SDG precision >= 92%; zero false SDGs on non-programmatic roles."
        )
        print("---")

        records: List[Dict[str, Any]] = []
        covered = 0
        with_sdg = 0
        non_prog_with_sdg = 0
        for row in sample:
            result = classify_job(
                row.get("title") or "",
                row.get("description") or "",
                org_name=row.get("org_name"),
            )
            if result["impact_domain"]:
                covered += 1
            if result["sdgs"]:
                with_sdg += 1
            if result["functional_role"] and result["sdgs"]:
                non_prog_with_sdg += 1
            record = {
                "id": row["id"],
                "source": row["source_name"],
                "title": row.get("title"),
                "has_description": bool(row.get("has_description")),
                "impact_domain": result["impact_domain"],
                "sdgs": result["sdgs"],
                "functional_role": result["functional_role"],
                "confidence_overall": result["confidence_overall"],
                "low_confidence": result["low_confidence"],
                "low_confidence_reason": result["low_confidence_reason"],
            }
            records.append(record)
            print(
                f"{row['source_name']} | {_safe(row.get('title') or '', 70)} | "
                f"domains={result['impact_domain']} sdgs={result['sdgs']} "
                f"roles={result['functional_role']} "
                f"low={result['low_confidence']}"
            )

        print("---")
        print(
            f"coverage_domains={covered}/{len(sample)} "
            f"({(100.0 * covered / len(sample)) if sample else 0:.1f}%)"
        )
        print(
            f"with_sdgs={with_sdg}/{len(sample)} "
            f"non_programmatic_rows_with_sdg={non_prog_with_sdg}"
        )
        if args.json_out:
            with open(args.json_out, "w", encoding="utf-8") as fh:
                json.dump(records, fh, ensure_ascii=False, indent=2)
            print(f"wrote {args.json_out}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
