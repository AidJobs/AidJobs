r"""Readonly export of a stratified US open-job sample for T2-09 hand-labelling.

Writes a CSV with empty ``gold`` for the owner to fill. Does not run the
classifier into the gold column (blind labelling). Default size 220 (plan:
draw 220–230 for 200 labelled).

Requires AIDJOBS_READONLY_DB_URL via scripts/with-readonly-db.ps1.

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe `
        apps\backend\scripts\export_work_modality_sample.py `
        --out work_modality_us_sample.csv
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import re
import sys
from pathlib import Path
from typing import Any

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
READONLY_ROLE = "aidjobs_readonly"

_KW = re.compile(
    r"\b(?:remote|hybrid|home[- ]based|work(?:ing)?\s+from\s+home|\bwfh\b|telework)\b",
    re.IGNORECASE,
)
_OR_REMOTE = re.compile(
    r"\b\w[\w\s,./&-]{0,40}\bor\s+remote\b|\bremote\s+or\s+\w",
    re.IGNORECASE,
)

US_OPEN_SQL = """
    SELECT j.id::text AS id,
           COALESCE(s.org_name, j.org_name, '') AS org_name,
           j.title,
           j.location_raw AS location,
           LEFT(COALESCE(j.description, j.description_snippet, ''), 4000) AS description,
           COALESCE(j.is_remote, FALSE) AS is_remote
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
      AND UPPER(COALESCE(j.country_iso, '')) = 'US'
    ORDER BY j.id
"""


def _one(cursor, sql: str) -> Any:
    cursor.execute(sql)
    return cursor.fetchone()[0]


def _bucket(row: dict[str, Any]) -> str:
    title = row.get("title") or ""
    location = row.get("location") or ""
    description = row.get("description") or ""
    blob = f"{title} {location} {description}"
    if _OR_REMOTE.search(f"{title} {location}"):
        return "or_remote"
    if bool(row.get("is_remote")):
        return "is_remote"
    if _KW.search(blob):
        return "keyword"
    return "none"


def stratified_sample(
    rows: list[dict[str, Any]],
    *,
    n: int,
    seed: int,
) -> list[dict[str, Any]]:
    """~70 is_remote, ~70 keyword-not-remote, ~60 none; oversample or_remote."""
    rng = random.Random(seed)
    buckets: dict[str, list[dict[str, Any]]] = {
        "is_remote": [],
        "keyword": [],
        "none": [],
        "or_remote": [],
    }
    for row in rows:
        buckets[_bucket(row)].append(row)
    for key in buckets:
        rng.shuffle(buckets[key])

    targets = {"is_remote": 70, "keyword": 70, "none": 60, "or_remote": 20}
    # Scale if n != 220.
    scale = n / 220.0
    picked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for key, target in targets.items():
        take = max(0, int(round(target * scale)))
        for row in buckets[key][:take]:
            if row["id"] not in seen:
                seen.add(row["id"])
                picked.append(row)
    # Top up from remaining pools if short.
    rest = [r for r in rows if r["id"] not in seen]
    rng.shuffle(rest)
    for row in rest:
        if len(picked) >= n:
            break
        picked.append(row)
        seen.add(row["id"])
    rng.shuffle(picked)
    return picked[:n]


def main(argv=None, environ=None, connect=None) -> int:
    parser = argparse.ArgumentParser(
        description="Export US sample CSV for work_modality labelling.",
    )
    parser.add_argument("--out", type=Path, required=True, help="Output CSV path")
    parser.add_argument("--n", type=int, default=220, help="Sample size (default 220)")
    parser.add_argument("--seed", type=int, default=20261219, help="RNG seed")
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    connect = psycopg2.connect if connect is None else connect

    url = environ.get(READONLY_URL_VAR)
    if not url:
        print(f"{READONLY_URL_VAR} is not set; run through scripts/with-readonly-db.ps1")
        return 2

    conn = connect(url, connect_timeout=10, application_name="aidjobs-work-modality-export")
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            if _one(cur, "SHOW transaction_read_only") != "on":
                print("refused: the session is not read-only")
                return 1
            role = _one(cur, "SELECT current_user")
            if role != READONLY_ROLE:
                print(f"refused: signed in as {role}, not {READONLY_ROLE}")
                return 1
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(US_OPEN_SQL)
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, rec)) for rec in cur.fetchall()]
        conn.rollback()
    finally:
        conn.close()

    sample = stratified_sample(rows, n=args.n, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["id", "gold", "org_name", "title", "location", "description"],
        )
        writer.writeheader()
        for row in sample:
            writer.writerow(
                {
                    "id": row["id"],
                    "gold": "",
                    "org_name": row.get("org_name") or "",
                    "title": row.get("title") or "",
                    "location": row.get("location") or "",
                    "description": row.get("description") or "",
                }
            )
    print(f"wrote {len(sample)} rows to {args.out} (from {len(rows)} US open jobs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
