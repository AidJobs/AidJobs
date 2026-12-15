#!/usr/bin/env python3
"""Run on the Lightsail host. Schema-only public dump. Prints nothing secret.

aidjobs_app lacks SELECT on some public tables, so pg_dump --schema=public fails.
Strategy: pg_dump --table for every table with SELECT; catalog DDL for the rest.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

import psycopg2

ENV_PATH = Path("/home/ubuntu/AidJobs/apps/backend/.env")
RAW = Path("/tmp/aidjobs-schema-baseline-raw.sql")
OUT = Path("/tmp/aidjobs-schema-baseline.sql")


def load_env(path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        vals[key.strip()] = value.strip().strip('"').strip("'")
    return vals


def connect(url: str):
    parsed = urlparse(url)
    return psycopg2.connect(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 5432,
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        dbname=(parsed.path or "/").lstrip("/") or "aidjobs",
        sslmode="disable",
    ), parsed


def list_tables(conn) -> tuple[list[str], list[str]]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT c.relname, has_table_privilege(c.oid, 'SELECT') AS can_select
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
        ORDER BY 1
        """
    )
    can, cannot = [], []
    for name, ok in cur.fetchall():
        (can if ok else cannot).append(name)
    return can, cannot


def catalog_create_table(conn, table: str) -> str:
    """Minimal CREATE TABLE + PK/UNIQUE/CHECK from catalogs (no SELECT on table)."""
    cur = conn.cursor()
    cur.execute(
        """
        SELECT a.attname,
               pg_catalog.format_type(a.atttypid, a.atttypmod) AS typ,
               a.attnotnull,
               pg_get_expr(ad.adbin, ad.adrelid) AS def
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef ad ON ad.adrelid = a.attrelid AND ad.adnum = a.attnum
        WHERE n.nspname = 'public' AND c.relname = %s
          AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY a.attnum
        """,
        (table,),
    )
    cols = cur.fetchall()
    if not cols:
        raise RuntimeError(f"no columns for public.{table}")

    col_sql = []
    for name, typ, notnull, default in cols:
        piece = f'    "{name}" {typ}'
        if default is not None:
            piece += f" DEFAULT {default}"
        if notnull:
            piece += " NOT NULL"
        col_sql.append(piece)

    cur.execute(
        """
        SELECT conname, pg_get_constraintdef(oid, true)
        FROM pg_constraint
        WHERE conrelid = %s::regclass
          AND contype IN ('p', 'u', 'c')
        ORDER BY contype, conname
        """,
        (f"public.{table}",),
    )
    for conname, cdef in cur.fetchall():
        col_sql.append(f'    CONSTRAINT "{conname}" {cdef}')

    body = ",\n".join(col_sql)
    out = [f'CREATE TABLE public."{table}" (', body, ");", ""]

    cur.execute(
        """
        SELECT indexdef
        FROM pg_indexes
        WHERE schemaname = 'public' AND tablename = %s
          AND indexname NOT IN (
            SELECT conname FROM pg_constraint
            WHERE conrelid = %s::regclass AND contype IN ('p', 'u')
          )
        ORDER BY indexname
        """,
        (table, f"public.{table}"),
    )
    for (indexdef,) in cur.fetchall():
        # Ensure IF NOT EXISTS is not required; keep dump style.
        out.append(indexdef + ";")
        out.append("")

    cur.execute(
        """
        SELECT pg_get_triggerdef(t.oid, true)
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = %s AND NOT t.tgisinternal
        ORDER BY t.tgname
        """,
        (table,),
    )
    for (tdef,) in cur.fetchall():
        out.append(tdef + ";")
        out.append("")

    return "\n".join(out)


def main() -> int:
    vals = load_env(ENV_PATH)
    url = vals.get("AIDJOBS_DB_URL") or vals.get("DATABASE_URL")
    if not url:
        sys.stderr.write("AIDJOBS_DB_URL missing\n")
        return 2

    conn, parsed = connect(url)
    try:
        conn.set_session(readonly=True, autocommit=True)
        can, cannot = list_tables(conn)
        print(f"dump_tables={len(can)} catalog_tables={len(cannot)}")

        password = unquote(parsed.password or "")
        env = os.environ.copy()
        env["PGPASSWORD"] = password
        env["PGSSLMODE"] = "disable"

        cmd = [
            "pg_dump",
            "-h",
            parsed.hostname or "127.0.0.1",
            "-p",
            str(parsed.port or 5432),
            "-U",
            unquote(parsed.username or ""),
            "-d",
            (parsed.path or "/").lstrip("/") or "aidjobs",
            "--schema-only",
            "--no-owner",
            "--no-privileges",
            "-f",
            str(RAW),
        ]
        for table in can:
            cmd.extend(["--table", f"public.{table}"])

        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        env["PGPASSWORD"] = ""
        if result.returncode != 0:
            err = result.stderr or result.stdout or "pg_dump failed"
            err = re.sub(r"password=\S+", "password=***", err, flags=re.I)
            sys.stderr.write(err[:2000] + "\n")
            return result.returncode

        raw = RAW.read_text(encoding="utf-8", errors="replace")
        lines = [ln for ln in raw.splitlines() if "SET (pg_attver=" not in ln]

        catalog_parts = [
            "",
            "-- ---------------------------------------------------------------------------",
            "-- Tables without SELECT for aidjobs_app: DDL from pg_catalog (read-only).",
            "-- ---------------------------------------------------------------------------",
            "",
        ]
        for table in cannot:
            catalog_parts.append(f"-- catalog DDL: public.{table}")
            catalog_parts.append(catalog_create_table(conn, table))

        # Also dump public functions/sequences referenced? pg_dump --table includes owned sequences.
        # Dump remaining public functions used by triggers on catalog tables if missing.
        cur = conn.cursor()
        cur.execute(
            """
            SELECT pg_get_functiondef(p.oid)
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND p.prokind = 'f'
            ORDER BY p.proname
            """
        )
        funcs = [row[0] for row in cur.fetchall() if row[0]]
    finally:
        conn.close()

    header = (
        "-- AidJobs production public-schema baseline (T1-04 / W-67).\n"
        "-- Generated read-only on the Lightsail host.\n"
        "-- Tables with SELECT for aidjobs_app: pg_dump --schema-only --table=...\n"
        "-- Tables without SELECT: CREATE TABLE/indexes/triggers from pg_catalog.\n"
        "-- No row data. RDS-only SET (pg_attver=...) lines stripped for vanilla PostgreSQL 17 / CI.\n"
        "-- Already-applied infra/migrations/*.sql are absorbed into this file; do not re-run them on a fresh DB.\n"
        "-- Auth schema / Supabase-era roles are intentionally omitted (public only).\n"
        "\n"
    )

    # Prepend public functions so triggers compile (dedupe by body presence in dump).
    func_block = ["-- public functions", ""]
    for fdef in funcs:
        # Skip if already in the pg_dump output
        if fdef.split("(")[0] in raw:
            continue
        func_block.append(fdef + ";")
        func_block.append("")

    body = "\n".join(lines) + "\n" + "\n".join(func_block) + "\n".join(catalog_parts)
    # Final pg_attver strip on whole body
    body_lines = [ln for ln in body.splitlines() if "SET (pg_attver=" not in ln]
    OUT.write_text(header + "\n".join(body_lines) + "\n", encoding="utf-8")
    create_count = sum(1 for ln in body_lines if re.search(r"(?i)CREATE TABLE", ln))
    print(f"ok bytes={OUT.stat().st_size} create_table={create_count}")
    RAW.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
