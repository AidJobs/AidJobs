r"""Dry-run (default) and apply EIN matching for T2-05 Slice C.

Matches ``organisations.name`` against IRS EO BMF ``NAME`` (eo1–eo4 under
``tools/survey/raw/``, gitignored). Refresh BMF with:

    python tools/survey/us_state_counts.py download

See ``docs/architecture/t2-05-slice-c-irs-bmf-path-2026-12-17.md``.

Default mode is read-only: AIDJOBS_READONLY_DB_URL, transaction_read_only=on,
role aidjobs_readonly. Writes only organisation tax fields (never jobs).

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe `
        apps\backend\scripts\match_organisation_eins.py

``--apply`` requires aidjobs_app (never postgres), a separate owner approval,
and a verified backup of organisations first. Do not run ``--apply`` without
that approval.

``--names-file`` skips the database (fixtures / offline dry-run).
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.ein_match import (  # noqa: E402
    STATUS_AMBIGUOUS,
    STATUS_MATCHED,
    STATUS_UNMATCHED,
    apply_payload,
    build_bmf_name_index,
    match_organisations,
)

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
APPLY_URL_VARS = ("DATABASE_URL", "AIDJOBS_DB_URL", "AIDJOBS_APP_DB_URL")
READONLY_ROLE = "aidjobs_readonly"
APPLY_ROLE = "aidjobs_app"

BMF_FILES = ("irs_eo1.csv", "irs_eo2.csv", "irs_eo3.csv", "irs_eo4.csv")

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BMF_DIR = REPO_ROOT / "tools" / "survey" / "raw"

SELECT_SQL = """
    SELECT id,
           name,
           ein,
           irs_subsection,
           ein_match_basis,
           excluded_reason
      FROM organisations
     ORDER BY name
"""

UPDATE_SQL = """
    UPDATE organisations
       SET ein = %(ein)s,
           irs_subsection = %(irs_subsection)s,
           ein_match_basis = %(ein_match_basis)s,
           ein_matched_at = NOW(),
           excluded_reason = %(excluded_reason)s,
           updated_at = NOW()
     WHERE id = %(id)s
"""


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def _resolve_apply_url(environ) -> str | None:
    for var in APPLY_URL_VARS:
        val = environ.get(var)
        if val:
            return val
    return None


def default_bmf_dir() -> Path:
    return DEFAULT_BMF_DIR


def load_bmf_rows(bmf_dir: Path) -> list[dict[str, str]]:
    """Load eo1–eo4 CSV dict rows from ``bmf_dir`` (irs_eoN.csv names)."""
    rows: list[dict[str, str]] = []
    missing: list[str] = []
    for name in BMF_FILES:
        path = bmf_dir / name
        if not path.is_file():
            missing.append(name)
            continue
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                rows.append({key: (value or "") for key, value in row.items()})
    if missing:
        raise FileNotFoundError(
            "BMF files missing under {}: {}. "
            "Run: python tools/survey/us_state_counts.py download".format(
                bmf_dir,
                ", ".join(missing),
            )
        )
    if not rows:
        raise ValueError(f"no BMF rows loaded from {bmf_dir}")
    return rows


def load_names_file(path: Path) -> list[dict[str, Any]]:
    """One organisation name per non-empty line (comments start with #)."""
    orgs: list[dict[str, Any]] = []
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        orgs.append(
            {
                "id": f"names-file-{index}",
                "name": text,
                "ein": None,
                "irs_subsection": None,
                "ein_match_basis": None,
                "excluded_reason": None,
            }
        )
    return orgs


def fetch_organisations(cursor) -> list[dict[str, Any]]:
    cursor.execute(SELECT_SQL)
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, rec)) for rec in cursor.fetchall()]


def evaluate(
    organisations: list[dict[str, Any]],
    bmf_rows: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Counter]:
    index = build_bmf_name_index(bmf_rows)
    results = match_organisations(organisations, index)
    changes: list[dict[str, Any]] = []
    tally: Counter = Counter()
    tally["scanned"] = len(results)
    for result in results:
        tally[result["status"]] += 1
        if result["status"] == STATUS_MATCHED and result.get("excluded_reason"):
            tally["matched_excluded"] += 1
            tally[f"excluded:{result['excluded_reason']}"] += 1
        elif result["status"] == STATUS_MATCHED:
            tally["matched_eligible"] += 1
        payload = apply_payload(result)
        if payload is None:
            if result["status"] != STATUS_AMBIGUOUS:
                tally["unchanged"] += 1
            continue
        change = {"id": result["id"], "name": result["name"], **payload}
        changes.append(change)
        tally["would_change"] += 1
    return results, changes, tally


def print_report(
    results: list[dict[str, Any]],
    changes: list[dict[str, Any]],
    tally: Counter,
    out: Callable[..., None],
    *,
    samples: int,
) -> None:
    out(f"scanned organisations: {tally['scanned']}")
    out(f"matched: {tally.get(STATUS_MATCHED, 0)}")
    out(f"  eligible (no excluded_reason): {tally.get('matched_eligible', 0)}")
    out(f"  excluded (D-5 / non-c3): {tally.get('matched_excluded', 0)}")
    for key in sorted(k for k in tally if k.startswith("excluded:")):
        out(f"    {key.split(':', 1)[1]}: {tally[key]}")
    out(f"ambiguous: {tally.get(STATUS_AMBIGUOUS, 0)}")
    out(f"unmatched: {tally.get(STATUS_UNMATCHED, 0)}")
    out(f"would_change on apply: {tally.get('would_change', 0)}")
    if tally.get("unchanged"):
        out(f"unchanged (already written): {tally['unchanged']}")

    if samples <= 0:
        return

    def _sample(label: str, predicate) -> None:
        rows = [r for r in results if predicate(r)][:samples]
        if not rows:
            return
        out("")
        out(f"sample {label} (up to {samples}):")
        for row in rows:
            if row["status"] == STATUS_MATCHED:
                out(
                    f"  {row['name']!r} -> EIN {row['ein']} "
                    f"sub={row['irs_subsection']!r} "
                    f"excluded={row['excluded_reason']!r}"
                )
            elif row["status"] == STATUS_AMBIGUOUS:
                out(
                    f"  {row['name']!r} -> ambiguous EINs "
                    f"{','.join(row['candidate_eins'])}"
                )
            else:
                out(f"  {row['name']!r} -> unmatched")

    _sample("matched", lambda r: r["status"] == STATUS_MATCHED)
    _sample("ambiguous", lambda r: r["status"] == STATUS_AMBIGUOUS)
    _sample("unmatched", lambda r: r["status"] == STATUS_UNMATCHED)


def main(argv=None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run or apply AidJobs organisation EIN match (T2-05 Slice C).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write organisation tax fields using aidjobs_app (default is dry-run).",
    )
    parser.add_argument(
        "--bmf-dir",
        type=Path,
        default=None,
        help=f"Directory with irs_eo1.csv … irs_eo4.csv (default: {DEFAULT_BMF_DIR})",
    )
    parser.add_argument(
        "--names-file",
        type=Path,
        default=None,
        help="Skip DB: match these organisation names (one per line) against BMF.",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=15,
        help="How many samples per status bucket to print",
    )
    parser.add_argument(
        "--skip-name",
        action="append",
        default=[],
        help="Organisation name to exclude from writes (repeatable; exact organisations.name).",
    )
    args = parser.parse_args(argv)
    if args.samples < 0:
        out("samples must be >= 0")
        return 2
    if args.apply and args.names_file is not None:
        out("refused: --apply cannot be used with --names-file")
        return 2
    skip_names = {name for name in (args.skip_name or []) if name}

    environ = os.environ if environ is None else environ
    connect = psycopg2.connect if connect is None else connect
    bmf_dir = Path(args.bmf_dir) if args.bmf_dir is not None else default_bmf_dir()

    try:
        bmf_rows = load_bmf_rows(bmf_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        out(f"could not load BMF ({type(exc).__name__}): {exc}")
        return 1

    out(f"bmf_dir: {bmf_dir}")
    out(f"bmf_rows_loaded: {len(bmf_rows)}")

    if args.names_file is not None:
        try:
            organisations = load_names_file(Path(args.names_file))
        except OSError as exc:
            out(f"could not read names file ({type(exc).__name__})")
            return 1
        results, changes, tally = evaluate(organisations, bmf_rows)
        out("mode: dry-run (names-file; no database)")
        print_report(results, changes, tally, out, samples=args.samples)
        return 0

    if args.apply:
        url = _resolve_apply_url(environ)
        if not url:
            out("DATABASE_URL, AIDJOBS_DB_URL, or AIDJOBS_APP_DB_URL is not set")
            return 2
        app_name = "aidjobs-ein-match-apply"
    else:
        url = environ.get(READONLY_URL_VAR)
        if not url:
            out(f"{READONLY_URL_VAR} is not set; run this through scripts/with-readonly-db.ps1")
            return 2
        app_name = "aidjobs-ein-match-dryrun"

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
            organisations = fetch_organisations(cur)
            results, changes, tally = evaluate(organisations, bmf_rows)
            if skip_names:
                skipped = [c for c in changes if c.get("name") in skip_names]
                changes = [c for c in changes if c.get("name") not in skip_names]
                tally["skipped_by_name"] = len(skipped)
                tally["would_change"] = len(changes)
                for row in skipped:
                    out(f"skip-name: {row['name']!r} (no write)")
            print_report(results, changes, tally, out, samples=args.samples)

            if args.apply:
                for change in changes:
                    cur.execute(
                        UPDATE_SQL,
                        {
                            "id": change["id"],
                            "ein": change["ein"],
                            "irs_subsection": change["irs_subsection"],
                            "ein_match_basis": change["ein_match_basis"],
                            "excluded_reason": change["excluded_reason"],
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
        out(f"ein match failed ({type(exc).__name__})")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
