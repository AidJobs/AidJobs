#!/usr/bin/env python3
"""AidJobs schema migration runner (T1-05 / W-70).

check  — report absorbed / applied / pending active / held; exit 1 if active pending
         (unless --allow-pending). Read-only against the migrate URL when the tracking
         table exists. If AIDJOBS_MIGRATE_DB_URL is unset: exit 0 when [active] is empty
         (role not created yet); exit 1 when [active] is non-empty (fail closed until Gate B).
apply  — ensure tracking table, bootstrap absorbed rows, apply [active] files in order.
         Refuses held/ paths and *_rollback.sql. Requires AIDJOBS_MIGRATE_DB_URL.
         Deploy runs apply then check (pre-apply check aborts first-time bootstrap).

The application must not import or call this module. Prints nothing secret.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

try:
    import psycopg2
except ImportError:
    sys.stderr.write("psycopg2 is required\n")
    sys.exit(2)

REPO = Path(__file__).resolve().parents[3]
MIGRATIONS = REPO / "infra" / "migrations"
HELD_DIR = MIGRATIONS / "held"
MANIFEST = MIGRATIONS / "manifest.txt"
TABLE = "aidjobs_schema_migrations"
ENV_URL = "AIDJOBS_MIGRATE_DB_URL"
BACKEND_ENV = Path(__file__).resolve().parents[1] / ".env"

CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS public.{TABLE} (
    filename text PRIMARY KEY,
    checksum text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now(),
    kind text NOT NULL CHECK (kind = ANY (ARRAY['absorbed'::text, 'applied'::text]))
);
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_manifest(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"absorbed": [], "active": [], "held": []}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[(absorbed|active|held)\]$", line, re.I)
        if m:
            current = m.group(1).lower()
            continue
        if current is None:
            raise SystemExit(f"manifest entry before a section: {line}")
        if "/" in line or "\\" in line or line.endswith("_rollback.sql"):
            raise SystemExit(f"refused manifest entry: {line}")
        sections[current].append(line)
    return sections


def load_manifest() -> dict[str, list[str]]:
    if not MANIFEST.is_file():
        raise SystemExit(f"missing {MANIFEST}")
    return _parse_manifest(MANIFEST.read_text(encoding="utf-8"))


def resolve_active(name: str) -> Path:
    path = MIGRATIONS / name
    if not path.is_file():
        raise SystemExit(f"active migration missing: {name}")
    if HELD_DIR.resolve() in path.resolve().parents:
        raise SystemExit(f"refused: {name} is under held/")
    return path


def held_files_on_disk() -> list[str]:
    if not HELD_DIR.is_dir():
        return []
    return sorted(
        p.name
        for p in HELD_DIR.glob("*.sql")
        if not p.name.endswith("_rollback.sql")
    )


def migrate_url() -> str:
    """URL from the environment, or AIDJOBS_MIGRATE_DB_URL in apps/backend/.env (never printed)."""
    url = os.environ.get(ENV_URL, "").strip()
    if url:
        return url
    if not BACKEND_ENV.is_file():
        return ""
    for line in BACKEND_ENV.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == ENV_URL:
            return value.strip().strip('"').strip("'")
    return ""


def connect(url: str):
    parsed = urlparse(url)
    return psycopg2.connect(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 5432,
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        dbname=(parsed.path or "/").lstrip("/") or "postgres",
        connect_timeout=10,
        sslmode=os.environ.get("PGSSLMODE", "prefer"),
    )


def ensure_table(cur) -> None:
    cur.execute(CREATE_TABLE_SQL)


def applied_rows(cur) -> dict[str, tuple[str, str]]:
    cur.execute(
        f"SELECT filename, checksum, kind FROM public.{TABLE} ORDER BY filename"
    )
    return {r[0]: (r[1], r[2]) for r in cur.fetchall()}


def bootstrap_absorbed(cur, absorbed: list[str]) -> int:
    """Record absorbed filenames without running SQL. Missing files are skipped with a note
    (legacy names such as migration_fix_sources_table.sql may live only in history)."""
    n = 0
    for name in absorbed:
        path = MIGRATIONS / name
        if not path.is_file():
            # Still record a stable placeholder checksum so bootstrap is idempotent.
            checksum = hashlib.sha256(f"missing:{name}".encode()).hexdigest()
        else:
            checksum = _sha256(path)
        cur.execute(
            f"""
            INSERT INTO public.{TABLE} (filename, checksum, kind)
            VALUES (%s, %s, 'absorbed')
            ON CONFLICT (filename) DO NOTHING
            """,
            (name, checksum),
        )
        n += cur.rowcount
    return n


def _find_psql() -> str | None:
    found = shutil.which("psql")
    if found:
        return found
    # Windows installer layout (CI/Linux always has psql on PATH).
    root = Path(r"C:\Program Files\PostgreSQL")
    if root.is_dir():
        candidates = sorted(root.glob(r"*\bin\psql.exe"), reverse=True)
        if candidates:
            return str(candidates[0])
    return None


def _run_psql_file(url: str, path: Path) -> None:
    """Apply a multi-statement .sql file (BEGIN/COMMIT, etc.) via psql ON_ERROR_STOP."""
    psql = _find_psql()
    if not psql:
        raise SystemExit("psql not found on PATH (required to apply migrations)")
    parsed = urlparse(url)
    env = os.environ.copy()
    env["PGPASSWORD"] = unquote(parsed.password or "")
    env["PGSSLMODE"] = env.get("PGSSLMODE", "prefer")
    cmd = [
        psql,
        "-X",
        "-v",
        "ON_ERROR_STOP=1",
        "-h",
        parsed.hostname or "127.0.0.1",
        "-p",
        str(parsed.port or 5432),
        "-U",
        unquote(parsed.username or ""),
        "-d",
        (parsed.path or "/").lstrip("/") or "postgres",
        "-f",
        str(path),
    ]
    try:
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    finally:
        env["PGPASSWORD"] = ""
    if result.returncode != 0:
        # Never echo connection details; stderr from psql may include SQL text only.
        err = (result.stderr or result.stdout or "psql failed")[-2000:]
        sys.stderr.write(err + "\n")
        raise SystemExit(f"psql failed for {path.name} (exit {result.returncode})")


def apply_one(conn, url: str, name: str) -> None:
    path = resolve_active(name)
    checksum = _sha256(path)
    # File may contain its own BEGIN/COMMIT; run outside an outer transaction.
    # psycopg2 refuses set_session/autocommit changes while a transaction is open
    # (e.g. after applied_rows SELECT). End it before toggling.
    if not conn.autocommit:
        conn.commit()
    was = conn.autocommit
    conn.autocommit = True
    try:
        _run_psql_file(url, path)
    finally:
        conn.autocommit = was
    cur = conn.cursor()
    cur.execute(
        f"""
        INSERT INTO public.{TABLE} (filename, checksum, kind)
        VALUES (%s, %s, 'applied')
        """,
        (name, checksum),
    )


def cmd_check(args: argparse.Namespace) -> int:
    manifest = load_manifest()
    held_disk = held_files_on_disk()
    held_listed = set(manifest["held"])
    url = migrate_url()

    print(f"manifest absorbed={len(manifest['absorbed'])} "
          f"active={len(manifest['active'])} held_listed={len(held_listed)}")
    print(f"held on disk (non-rollback)={held_disk}")

    extra_held = sorted(set(held_disk) - held_listed)
    missing_held = sorted(held_listed - set(held_disk))
    if extra_held:
        print(f"warning: held/ files not in manifest [held]: {extra_held}")
    if missing_held:
        sys.stderr.write(f"held listed but missing under held/: {missing_held}\n")
        return 1

    # Guard: no active name may resolve under held/
    for name in manifest["active"]:
        if (HELD_DIR / name).is_file():
            sys.stderr.write(f"refused: active entry is held: {name}\n")
            return 1
        if name.endswith("_rollback.sql"):
            sys.stderr.write(f"refused: rollback in active: {name}\n")
            return 1

    if not url:
        print(f"{ENV_URL} unset; migrate role not configured — skip DB check "
              "(create role is a separate owner approval).")
        if manifest["active"] and not args.allow_pending:
            # Without a URL we cannot apply; fail closed if something is queued.
            sys.stderr.write(
                "active migrations are pending but migrate URL is unset; "
                "set AIDJOBS_MIGRATE_DB_URL after the role exists, or clear [active].\n"
            )
            return 1
        return 0

    conn = connect(url)
    try:
        conn.set_session(readonly=True, autocommit=True)
        cur = conn.cursor()
        cur.execute(
            "SELECT to_regclass(%s)",
            (f"public.{TABLE}",),
        )
        exists = cur.fetchone()[0]
        if not exists:
            print(f"tracking table public.{TABLE} absent "
                  f"(pending active={len(manifest['active'])})")
            if manifest["active"] and not args.allow_pending:
                return 1
            return 0
        rows = applied_rows(cur)
    finally:
        conn.close()

    pending = [n for n in manifest["active"] if n not in rows]
    print(f"applied_rows={len(rows)} pending_active={pending}")

    # Checksum drift for already-recorded files that still exist
    for name, (checksum, kind) in rows.items():
        path = MIGRATIONS / name
        if path.is_file():
            now = _sha256(path)
            if now != checksum and not name.startswith("missing:"):
                # absorbed missing-file placeholders use synthetic checksums
                if checksum != hashlib.sha256(f"missing:{name}".encode()).hexdigest():
                    sys.stderr.write(
                        f"checksum changed for {kind} migration {name}; refuse\n"
                    )
                    return 1

    if pending and not args.allow_pending:
        sys.stderr.write(f"pending active migrations: {pending}\n")
        return 1
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    url = migrate_url()
    if not url:
        sys.stderr.write(f"{ENV_URL} is required for apply\n")
        return 2
    manifest = load_manifest()
    for name in manifest["active"]:
        if (HELD_DIR / name).is_file():
            sys.stderr.write(f"refused: will not apply held migration {name}\n")
            return 1

    conn = connect(url)
    try:
        conn.autocommit = False
        cur = conn.cursor()
        ensure_table(cur)
        boot = bootstrap_absorbed(cur, manifest["absorbed"])
        conn.commit()
        print(f"bootstrap absorbed inserted={boot}")

        rows = applied_rows(cur)
        for name in manifest["active"]:
            if name in rows:
                path = resolve_active(name)
                if _sha256(path) != rows[name][0]:
                    sys.stderr.write(f"checksum mismatch for applied {name}\n")
                    return 1
                print(f"skip already applied: {name}")
                continue
            print(f"apply {name}")
            apply_one(conn, url, name)
            conn.commit()
            print(f"ok {name}")
    except SystemExit:
        raise
    except Exception as exc:
        conn.rollback()
        # Never print connection strings; message only.
        sys.stderr.write(f"apply failed: {type(exc).__name__}\n")
        return 1
    finally:
        conn.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AidJobs migration runner (T1-05)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="Report status; fail if active pending")
    p_check.add_argument(
        "--allow-pending",
        action="store_true",
        help="Exit 0 even when active migrations are not yet applied",
    )

    sub.add_parser("apply", help="Bootstrap absorbed + apply [active] in order")

    args = parser.parse_args(argv)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "apply":
        return cmd_apply(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
