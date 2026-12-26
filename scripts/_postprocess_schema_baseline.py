"""One-shot / reusable cleaner for infra/schema_baseline.sql (T1-04 / W-67).

Strips psql \\restrict, Supabase-era RLS policies, and moves public functions
before CREATE TABLE so triggers load on vanilla PostgreSQL 17.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ABSORBED = [
    "migration_fix_sources_table.sql",
    "add_country_city_columns.sql",
    "add_job_deletion_audit.sql",
    "add_operation_index.sql",
    "phase2_observability.sql",
    "phase4_geocoding.sql",
    "phase4_quality_scoring.sql",
    "unicef_blank_desc_enrich_run_kind.sql",
    "w06_crawl_run_lifecycle.sql",
    "w37_captured_fields.sql",
    "w39_crawl_health_mail.sql",
    "w39_listing_ids_hash.sql",
    "w52_sources_status_check.sql",
    "w53_sources_type_check.sql",
    "w69_d7_first_seen.sql",
]
MANIFEST = Path(__file__).resolve().parents[1] / "infra" / "migrations" / "manifest.txt"


def held_from_manifest(text: str) -> list[str]:
    """Names under [held] in infra/migrations/manifest.txt (never applied by deploy)."""
    held: list[str] = []
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[(\w+)\]$", line)
        if m:
            section = m.group(1).lower()
        elif section == "held":
            held.append(line)
    return held


UNAPPLIED = held_from_manifest(MANIFEST.read_text(encoding="utf-8"))


def clean(raw: str) -> str:
    m = re.search(r"(?ms)^-- AidJobs production public-schema baseline.*?\n\n", raw)
    rest = raw[m.end() :] if m else raw

    rest = re.sub(r"(?m)^\\(?:un)?restrict\s+\S+\s*$", "", rest)

    func_re = re.compile(r"(?ms)^CREATE OR REPLACE FUNCTION .*?^\s*\$function\$\s*;\s*")
    functions = [f.strip() for f in func_re.findall(rest)]
    rest = func_re.sub("", rest)
    if not functions:
        raise SystemExit("no public functions extracted")

    # Policies / RLS: drop statement lines (comment headers left as harmless leftovers).
    rest = re.sub(r"(?ms)^CREATE POLICY\b.*?;\s*\n", "", rest)
    rest = re.sub(r"(?m)^ALTER TABLE\b.+ENABLE ROW LEVEL SECURITY\s*;\s*\n", "", rest)
    rest = re.sub(r"(?m)^-- public functions\s*\n", "", rest)
    rest = re.sub(r"\n{3,}", "\n\n", rest)

    create_idx = rest.find("CREATE TABLE")
    if create_idx < 0:
        raise SystemExit("no CREATE TABLE in baseline")
    prefix, suffix = rest[:create_idx], rest[create_idx:]
    func_block = (
        "--\n-- Public functions (before triggers that reference them)\n--\n\n"
        + "\n\n".join(functions)
        + "\n\n"
    )

    header = (
        "-- AidJobs production public-schema baseline (T1-04 / W-67).\n"
        "-- Generated read-only on the Lightsail host (hybrid: pg_dump for SELECT-able\n"
        "-- tables + pg_catalog DDL for the rest). No row data.\n"
        "-- RDS-only SET (pg_attver=...) stripped; psql restrict/unrestrict meta-commands stripped;\n"
        "-- Supabase-era CREATE POLICY / ENABLE ROW LEVEL SECURITY stripped for vanilla\n"
        "-- PostgreSQL 17 CI (app roles use BYPASSRLS; role CI uses infra/roles/).\n"
        "-- Auth schema omitted (public only).\n"
        "--\n"
        "-- Already-applied infra/migrations/*.sql absorbed into this file (do not re-run\n"
        "-- on a fresh DB built from this baseline):\n"
        f"--   {', '.join(ABSORBED)}\n"
        + (f"-- Unapplied (held): {', '.join(UNAPPLIED)}\n" if UNAPPLIED else "")
        + "--\n\n"
    )
    out = header + prefix + func_block + suffix
    out = re.sub(r"\n{3,}", "\n\n", out)
    if not out.endswith("\n"):
        out += "\n"
    return out


def validate(out: str) -> None:
    if re.search(r"(?m)^\\(?:un)?restrict\b", out):
        raise SystemExit("restrict markers remain")
    if re.search(r"(?m)^CREATE POLICY\b", out):
        raise SystemExit("CREATE POLICY remains")
    if re.search(r"(?m)^ALTER TABLE .+ ENABLE ROW LEVEL SECURITY\s*;", out):
        raise SystemExit("RLS enable remains")
    fn = out.find("CREATE OR REPLACE FUNCTION public.jobs_tsv_update")
    trig = out.find("CREATE TRIGGER jobs_tsv_trigger")
    if fn < 0 or trig < 0 or fn > trig:
        raise SystemExit("jobs_tsv_update must precede its trigger")


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "infra/schema_baseline.sql")
    out = clean(path.read_text(encoding="utf-8"))
    validate(out)
    path.write_text(out, encoding="utf-8")
    tables = re.findall(r"(?i)CREATE TABLE(?: IF NOT EXISTS)?\s+([^\s(]+)", out)
    print(f"ok path={path} bytes={path.stat().st_size} tables={len(tables)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
