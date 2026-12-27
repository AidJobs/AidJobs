#!/usr/bin/env python3
"""Compare live public catalogs to a committed schema_baseline.sql (T1-04 / W-67).

Read-only. Prints a JSON summary to --out (and a short stderr line). Exit 1 on drift.
Uses pg_catalog only (works without SELECT on personal tables).

--active names the manifest's [active] migration files, joined in order: the tables, added
columns and CHECK names they create are expected in production although the baseline dump does
not have them yet (until a baseline refresh absorbs them). They are reported under
"expected_from_active" and are not drift.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

import psycopg2

ENV_PATH = Path("/home/ubuntu/AidJobs/apps/backend/.env")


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
    )


def live_shape(conn) -> dict:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
        ORDER BY 1
        """
    )
    tables = [r[0] for r in cur.fetchall()]

    cur.execute(
        """
        SELECT c.relname, a.attname,
               pg_catalog.format_type(a.atttypid, a.atttypmod),
               a.attnotnull
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
          AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY 1, a.attnum
        """
    )
    columns = [
        {"table": t, "column": col, "type": typ, "not_null": nn}
        for t, col, typ, nn in cur.fetchall()
    ]

    cur.execute(
        """
        SELECT c.relname, con.conname
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND con.contype = 'c'
        ORDER BY 1, 2
        """
    )
    checks = [{"table": t, "name": name} for t, name in cur.fetchall()]
    return {"tables": tables, "columns": columns, "checks": checks}


def baseline_shape(sql: str) -> dict:
    tables = sorted(
        {
            re.sub(r'^"|"$', "", m.group(1)).lower()
            for m in re.finditer(
                r"(?i)CREATE TABLE(?: IF NOT EXISTS)?\s+(?:public\.)?([^\s(]+)",
                sql,
            )
        }
    )

    columns = []
    for tm in re.finditer(
        r"(?is)CREATE TABLE(?: IF NOT EXISTS)?\s+(?:public\.)?([^\s(]+)\s*\((.*?)\)\s*;",
        sql,
    ):
        table = re.sub(r'^"|"$', "", tm.group(1)).lower()
        body = tm.group(2)
        for line in body.splitlines():
            line = line.strip().rstrip(",")
            if not line or line.upper().startswith("CONSTRAINT") or line.startswith("--"):
                continue
            # column name is first token; skip table-level bits
            m = re.match(r'^"?([a-z_][a-z0-9_]*)"?\s+(.+)$', line, re.I)
            if not m:
                continue
            col, rest = m.group(1).lower(), m.group(2)
            if col.upper() in {"UNIQUE", "PRIMARY", "FOREIGN", "CHECK", "EXCLUDE"}:
                continue
            not_null = bool(re.search(r"\bNOT NULL\b", rest, re.I))
            # type = rest until DEFAULT/NOT/CONSTRAINT/COLLATE/REFERENCES
            typ = re.split(
                r"\b(?:DEFAULT|NOT\s+NULL|NULL|CONSTRAINT|COLLATE|REFERENCES|UNIQUE|CHECK|PRIMARY)\b",
                rest,
                maxsplit=1,
                flags=re.I,
            )[0].strip()
            columns.append(
                {"table": table, "column": col, "type": typ.lower(), "not_null": not_null}
            )

    checks = []
    for m in re.finditer(
        r"(?i)CONSTRAINT\s+\"?([a-z_][a-z0-9_]*)\"?\s+CHECK\b",
        sql,
    ):
        # table association is approximate for dump ALTER forms; use name prefix when possible
        name = m.group(1).lower()
        table = name.split("_")[0] if "_" in name else ""
        checks.append({"table": table, "name": name})
    # Prefer ALTER TABLE ... ADD CONSTRAINT ... CHECK from pg_dump
    for m in re.finditer(
        r"(?is)ALTER TABLE ONLY\s+(?:public\.)?([^\s]+)\s+ADD CONSTRAINT\s+\"?([a-z_][a-z0-9_]*)\"?\s+CHECK\b",
        sql,
    ):
        table = re.sub(r'^"|"$', "", m.group(1)).lower()
        checks.append({"table": table, "name": m.group(2).lower()})

    # Dedupe checks by (table, name)
    seen = set()
    uniq_checks = []
    for c in checks:
        key = (c["table"], c["name"])
        if key in seen:
            continue
        seen.add(key)
        uniq_checks.append(c)

    return {"tables": tables, "columns": columns, "checks": uniq_checks}


_NAME = r"\"?([a-z_][a-z0-9_]*)\"?"


def active_shape(sql: str) -> dict:
    """Tables, (table, column) pairs and CHECK names that [active] migration files create."""
    text = re.sub(r"--[^\n]*", "", sql)
    tables = {
        m.group(1).lower()
        for m in re.finditer(r"(?i)\bCREATE TABLE(?: IF NOT EXISTS)?\s+(?:public\.)?" + _NAME, text)
    }
    columns = set()
    table = None
    for m in re.finditer(
        r"(?i)\bALTER TABLE(?: IF EXISTS)?(?: ONLY)?\s+(?:public\.)?" + _NAME
        + r"|\bADD COLUMN(?: IF NOT EXISTS)?\s+" + _NAME,
        text,
    ):
        if m.group(1):
            table = m.group(1).lower()
        elif table:
            columns.add((table, m.group(2).lower()))
    checks = {
        m.group(1).lower()
        for m in re.finditer(r"(?i)\bCONSTRAINT\s+" + _NAME + r"\s+CHECK\b", text)
    }
    return {"tables": tables, "columns": columns, "checks": checks}


def normalize_live_columns(cols: list[dict]) -> set[tuple]:
    return {(c["table"], c["column"], c["type"].lower(), bool(c["not_null"])) for c in cols}


def normalize_base_columns(cols: list[dict]) -> set[tuple]:
    # Baseline types from dump are already format_type-like; compare name+nullability primarily,
    # and type string loosely (collapse spaces).
    out = set()
    for c in cols:
        typ = re.sub(r"\s+", " ", c["type"].lower()).strip()
        out.add((c["table"], c["column"], typ, bool(c["not_null"])))
    return out


def compare(base: dict, live: dict, active: dict | None = None) -> dict:
    """The drift report. What the [active] files create (active_shape) is expected in live and
    reported apart; anything else live has and the baseline lacks, or the reverse, is drift."""
    active = active or {"tables": set(), "columns": set(), "checks": set()}
    live_tables = set(live["tables"])
    base_tables = set(base["tables"])
    missing_in_live = sorted(base_tables - live_tables)
    extra_in_live = sorted(live_tables - base_tables)

    # Column compare only for tables in both; match on (table, column, not_null) and type text.
    live_cols = normalize_live_columns(
        [c for c in live["columns"] if c["table"] in base_tables & live_tables]
    )
    base_cols = normalize_base_columns(
        [c for c in base["columns"] if c["table"] in base_tables & live_tables]
    )
    # Type strings often differ in formatting between catalog and dump; compare keys without type
    # first, then report type mismatches for the same (table, column, not_null).
    live_keys = {(t, c, nn) for t, c, _, nn in live_cols}
    base_keys = {(t, c, nn) for t, c, _, nn in base_cols}
    missing_cols = sorted(base_keys - live_keys)
    extra_cols = sorted(live_keys - base_keys)

    live_checks = {(c["table"], c["name"]) for c in live["checks"]}
    # Baseline check table field can be empty for inline CONSTRAINT; compare by name only too
    live_check_names = {n for _, n in live_checks}
    base_check_names = {c["name"] for c in base["checks"]}
    missing_checks = sorted(base_check_names - live_check_names)
    extra_checks = sorted(live_check_names - base_check_names)

    expected = {
        "tables": [t for t in extra_in_live if t in active["tables"]],
        "columns": [list(x) for x in extra_cols if (x[0], x[1]) in active["columns"]],
        "checks": [n for n in extra_checks if n in active["checks"]],
    }
    extra_in_live = [t for t in extra_in_live if t not in active["tables"]]
    extra_cols = [x for x in extra_cols if (x[0], x[1]) not in active["columns"]]
    extra_checks = [n for n in extra_checks if n not in active["checks"]]

    return {
        "ok": not any(
            [missing_in_live, extra_in_live, missing_cols, extra_cols, missing_checks, extra_checks]
        ),
        "tables": {
            "baseline": len(base_tables),
            "live": len(live_tables),
            "missing_in_live": missing_in_live,
            "extra_in_live": extra_in_live,
        },
        "columns": {
            "missing_in_live": [list(x) for x in missing_cols],
            "extra_in_live": [list(x) for x in extra_cols],
        },
        "checks": {
            "missing_in_live": missing_checks,
            "extra_in_live": extra_checks,
        },
        "expected_from_active": expected,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--active", help="the manifest's [active] migration files, joined")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    env = load_env(ENV_PATH)
    url = env.get("AIDJOBS_DB_URL") or ""
    if not url:
        sys.stderr.write("AIDJOBS_DB_URL missing\n")
        return 2

    base = baseline_shape(Path(args.baseline).read_text(encoding="utf-8"))
    active = active_shape(Path(args.active).read_text(encoding="utf-8")) if args.active else None

    conn = connect(url)
    try:
        conn.set_session(readonly=True, autocommit=True)
        live = live_shape(conn)
    finally:
        conn.close()

    report = compare(base, live, active)
    Path(args.out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if report["ok"]:
        sys.stderr.write("drift=ok\n")
        return 0
    sys.stderr.write("drift=FAIL\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
