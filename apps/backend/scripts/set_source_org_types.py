#!/usr/bin/env python3
"""Set sources.org_type for a fixed allowlist (J1 Step B).

Dry-run: AIDJOBS_READONLY_DB_URL (or DATABASE_URL) with transaction_read_only.
Apply: AIDJOBS_APP_DB_URL only; refuses any other DB role. Updates org_type and
updated_at only. Does not crawl, touch jobs, or reindex search.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.open_job import open_jobs_sql  # noqa: E402

TARGETS: dict[str, str] = {
    "Clinton Foundation": "foundation",
    "Evidence Action": "ingo",
    "GiveDirectly": "ingo",
    "GiveWell": "foundation",
    "Médecins Sans Frontières USA (MSF USA)": "ingo",
    "Winrock International": "ingo",
    "World Relief": "ingo",
}
ALLOWED_TYPES = frozenset({"ngo", "ingo", "foundation", "charity"})


def _url() -> str:
    if "--apply" in sys.argv:
        u = (os.environ.get("AIDJOBS_APP_DB_URL") or "").strip()
        if not u:
            raise SystemExit("AIDJOBS_APP_DB_URL is required for --apply")
        return u
    u = (os.environ.get("AIDJOBS_READONLY_DB_URL") or os.environ.get("DATABASE_URL") or "").strip()
    if not u:
        raise SystemExit("AIDJOBS_READONLY_DB_URL or DATABASE_URL is required")
    return u


def _role(url: str) -> str:
    user = unquote(urlparse(url).username or "")
    return user.split(".")[0] if user else ""


def _connect(url: str, *, read_only: bool):
    import psycopg2
    from psycopg2.extras import RealDictCursor
    conn = psycopg2.connect(url, connect_timeout=15)
    conn.autocommit = False
    if read_only:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
    return conn, RealDictCursor


def _fetch_rows(cur, names: list[str]) -> list[dict[str, Any]]:
    cur.execute(
        f"""
        SELECT id::text AS id, org_name, org_type, status,
               (SELECT COUNT(*)::int FROM jobs j
                  WHERE j.source_id = s.id
                    AND {open_jobs_sql("j")}
                    AND UPPER(TRIM(COALESCE(j.country_iso, ''))) = 'US'
               ) AS us_open
        FROM sources s
        WHERE s.org_name = ANY(%s)
          AND s.status IS DISTINCT FROM 'deleted'
        ORDER BY s.org_name
        """,
        (names,),
    )
    return list(cur.fetchall())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    for t in TARGETS.values():
        if t not in ALLOWED_TYPES:
            raise SystemExit(f"refused: target type {t!r} not allowed")
    url = _url()
    role = _role(url)
    if args.apply and role != "aidjobs_app":
        raise SystemExit(f"refused: --apply requires aidjobs_app, got {role!r}")
    conn, factory = _connect(url, read_only=not args.apply)
    try:
        with conn.cursor(cursor_factory=factory) as cur:
            names = list(TARGETS.keys())
            rows = _fetch_rows(cur, names)
            found = {r["org_name"] for r in rows}
            missing = [n for n in names if n not in found]
            planned, skipped = [], []
            for r in rows:
                target = TARGETS[r["org_name"]]
                current = (r["org_type"] or "").strip()
                if current == target:
                    skipped.append((r, "already"))
                elif current and current != target:
                    skipped.append((r, f"conflict current={current!r}"))
                else:
                    planned.append(r)
            print(
                f"mode={'APPLY' if args.apply else 'DRY-RUN'} role={role or '?'} "
                f"found={len(rows)} planned={len(planned)} skipped={len(skipped)} missing={len(missing)}"
            )
            for r, why in skipped:
                print(f"  skip {r['org_name']}: {why} status={r['status']} us_open={r['us_open']} id={r['id']}")
            for r in planned:
                target = TARGETS[r["org_name"]]
                print(f"  set  {r['org_name']}: {r['org_type']!r} -> {target!r} status={r['status']} us_open={r['us_open']} id={r['id']}")
            if missing:
                for n in missing:
                    print(f"  MISSING {n}")
                return 2
            if args.apply and planned:
                for r in planned:
                    target = TARGETS[r["org_name"]]
                    cur.execute(
                        """
                        UPDATE sources
                        SET org_type = %s, updated_at = NOW()
                        WHERE id::text = %s
                          AND status IS DISTINCT FROM 'deleted'
                          AND (org_type IS NULL OR TRIM(org_type) = '')
                        RETURNING id::text, org_name, org_type
                        """,
                        (target, r["id"]),
                    )
                    got = cur.fetchone()
                    if not got:
                        raise SystemExit(f"update failed for {r['org_name']} id={r['id']}")
                    print(f"  wrote {got['org_name']} -> {got['org_type']}")
                conn.commit()
                print(f"committed {len(planned)} updates")
            elif args.apply:
                print("nothing to apply")
            else:
                conn.rollback()
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
